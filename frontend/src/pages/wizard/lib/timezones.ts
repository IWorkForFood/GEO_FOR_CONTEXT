/**
 * Часовые пояса участка для мастера. Время в БД хранится в UTC, а пояс проекта задаёт,
 * в каком времени его показывать и выгружать в документы (`project.timezone`, местное
 * время участка). Список — пояса России от запада к востоку; id — IANA-зона, как ждёт
 * бэкенд.
 */
export type TimezoneOption = { id: string; label: string }

export const TIMEZONES: TimezoneOption[] = [
  { id: 'Europe/Kaliningrad', label: 'UTC+2 · Калининград' },
  { id: 'Europe/Moscow', label: 'UTC+3 · Москва' },
  { id: 'Europe/Samara', label: 'UTC+4 · Самара' },
  { id: 'Asia/Yekaterinburg', label: 'UTC+5 · Екатеринбург' },
  { id: 'Asia/Omsk', label: 'UTC+6 · Омск' },
  { id: 'Asia/Krasnoyarsk', label: 'UTC+7 · Красноярск' },
  { id: 'Asia/Irkutsk', label: 'UTC+8 · Иркутск' },
  { id: 'Asia/Yakutsk', label: 'UTC+9 · Якутск' },
  { id: 'Asia/Vladivostok', label: 'UTC+10 · Владивосток' },
  { id: 'Asia/Magadan', label: 'UTC+11 · Магадан' },
  { id: 'Asia/Kamchatka', label: 'UTC+12 · Петропавловск-Камчатский' },
]

/** Пояс по умолчанию — сохраняет прежнее поведение мастера (был захардкожен). */
export const DEFAULT_TIMEZONE = 'Asia/Krasnoyarsk'
