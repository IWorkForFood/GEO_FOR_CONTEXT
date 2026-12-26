// Electron-супервизор: поднимает Python-бэк при старте и корректно гасит при выходе.
//
// Архитектура (ADR «Desktop packaging», опция B): Electron спавнит ПОРТАТИВНЫЙ Python
// (привезён бандлом, как pg-portable), тот по `USE_BUNDLED_DB=1` поднимает bundled
// PostgreSQL и гонит миграции (app.main._lifespan). Останов — graceful: закрываем
// дочерний stdin → launcher (app/desktop_launcher.py) ловит EOF → штатный shutdown
// uvicorn → lifespan finally → Postgres погашен. Так teardown не зависит от ОС-сигналов
// (на Windows SIGTERM = hard kill, при котором Postgres осиротел бы).

const { app, BrowserWindow } = require('electron');
const { spawn } = require('child_process');
const fs = require('fs');
const http = require('http');
const net = require('net');
const path = require('path');

const HOST = '127.0.0.1';
// Порт подбираем на старте: дефолтный 8000 часто занят (напр. docker-контейнером),
// тогда uvicorn не забиндится и бэк падает «before becoming ready». APP_PORT —
// явный override для dev. Заполняем PORT/URL в whenReady перед запуском бэка.
let PORT = Number(process.env.APP_PORT) || null;
let HEALTH_URL = ''; // /api/version — единственный always-on эндпоинт
let WINDOW_URL = ''; // демо-сценарии (app/webui.py)
const SHUTDOWN_GRACE_MS = 10000;

// Подобрать свободный TCP-порт на HOST: просим ОС (listen :0), читаем назначенный, закрываем.
function findFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.once('error', reject);
    srv.listen(0, HOST, () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

function buildUrls() {
  HEALTH_URL = `http://${HOST}:${PORT}/api/version`;
  // Окно грузит новый React-SPA (бэк раздаёт frontend/dist на `/`). Старая витрина
  // осталась на `/ui`. Переопределить цель можно через APP_URL.
  WINDOW_URL = process.env.APP_URL || `http://${HOST}:${PORT}/`;
}

let backend = null;
let backendExited = false;

// --- пути к бэку: dev (venv + репозиторий) vs packaged (resources/ рядом с бинарём) ---
function backendSpec() {
  const osName = process.platform === 'win32' ? 'windows' : 'linux';
  if (app.isPackaged) {
    // resources собирает packaging/build_resources.sh и кладёт рядом (extraResources).
    const root = process.resourcesPath; // .../resources: app/, migrations/, python/, pg-portable/
    const python = osName === 'windows'
      ? path.join(root, 'python', 'windows', 'python.exe')
      : path.join(root, 'python', 'linux', 'bin', 'python3');
    return {
      cmd: python,
      cwd: root, // чтобы `-m app.desktop_launcher` нашёл пакет app.*
      env: {
        APP_RESOURCE_ROOT: root,                       // alembic.ini / migrations / schema_v4.sql
        PG_BUNDLE_ROOT: path.join(root, 'pg-portable'), // портативный Postgres
      },
    };
  }
  // dev: интерпретатор из .venv, корень репозитория — на уровень выше electron/
  const repo = path.join(__dirname, '..');
  const python = osName === 'windows'
    ? path.join(repo, '.venv', 'Scripts', 'python.exe')
    : path.join(repo, '.venv', 'bin', 'python');
  return { cmd: process.env.BACKEND_CMD || python, cwd: repo, env: {} };
}

// Куда писать логи бэка: у packaged-GUI нет консоли (особенно на Windows), поэтому
// `inherit` там теряется. Пишем stdout+stderr бэка в файл в userData — он всегда есть и
// находится через `app.getPath('userData')` (Windows: %APPDATA%\<productName>\backend.log).
function backendLogPath() {
  const dir = app.getPath('userData');
  fs.mkdirSync(dir, { recursive: true });
  return path.join(dir, 'backend.log');
}

function startBackend() {
  const spec = backendSpec();
  const logPath = backendLogPath();
  // 'a' — дописываем между запусками; одна и та же ручка на stdout и stderr сохраняет их
  // порядок. stdin остаётся 'pipe': его закрытие = сигнал graceful-останова (before-quit).
  const logFd = fs.openSync(logPath, 'a');
  fs.writeSync(logFd, `\n=== backend start ${new Date().toISOString()} → ${logPath} ===\n`);
  if (!app.isPackaged) console.log(`[backend] logs → ${logPath}`);
  backend = spawn(spec.cmd, ['-m', 'app.desktop_launcher'], {
    cwd: spec.cwd,
    stdio: ['pipe', logFd, logFd],
    env: {
      STORAGE_ROOT: path.join(app.getPath('userData'), 'storage'),
      ...process.env, USE_BUNDLED_DB: '1', APP_PORT: String(PORT), ...spec.env,
    },
  });
  backend.on('exit', (code) => {
    backendExited = true;
    if (!app.isPackaged) console.log(`[backend] exited: ${code}`);
  });
  backend.on('error', (err) => {
    console.error(`[backend] spawn error: ${err.message}`);
  });
}

// Ждём готовности бэка (БД поднята + миграции прошли) по /api/version, иначе окно
// покажет пустоту, пока стартует Postgres.
function waitForBackend(retries = 120) {
  return new Promise((resolve, reject) => {
    const tick = () => {
      if (backendExited) return reject(new Error('backend exited before becoming ready'));
      const req = http.get(HEALTH_URL, (res) => { res.resume(); resolve(); });
      req.on('error', () => (--retries <= 0
        ? reject(new Error('backend not ready in time'))
        : setTimeout(tick, 500)));
    };
    tick();
  });
}

async function createWindow() {
  const win = new BrowserWindow({
    width: 1280,
    height: 800,
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true },
  });
  await win.loadURL(WINDOW_URL);
  return win;
}

// Один экземпляр: два бэка подрались бы за порт и за каталог данных Postgres.
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.whenReady().then(async () => {
    if (!PORT) PORT = await findFreePort();
    buildUrls();
    startBackend();
    try {
      await waitForBackend();
    } catch (err) {
      console.error(err.message);
      app.quit();
      return;
    }
    await createWindow();

    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow();
    });
  });
}

// Graceful teardown: закрыть stdin бэка → launcher гасит uvicorn → Postgres остановлен.
app.on('before-quit', (event) => {
  if (backend && !backendExited) {
    event.preventDefault();
    backend.stdin.end();                            // EOF -> штатный останов бэка
    backend.once('exit', () => app.exit(0));
    setTimeout(() => {                              // предохранитель, если завис
      if (!backendExited) backend.kill();           // последнее средство (может осиротить Postgres)
      app.exit(0);
    }, SHUTDOWN_GRACE_MS);
  }
});

app.on('window-all-closed', () => app.quit()); // гасим и на macOS: бэк ведёт БД, нельзя его бросать
