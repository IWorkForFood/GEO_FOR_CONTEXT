import fsd from '@feature-sliced/steiger-plugin'
import { defineConfig } from 'steiger'

export default defineConfig([
  ...fsd.configs.recommended,
  {
    // Внутри shared слоя допускаем прямые импорты между сегментами без публичного
    // API на каждый сегмент — это общий утилитарный слой (рекомендация из доков steiger).
    files: ['./src/shared/**'],
    rules: {
      'fsd/public-api': 'off',
    },
  },
  {
    // Слой app — композиция приложения: его сегменты (providers, router, styles)
    // именуются по роли в сборке, а не по «назначению» в смысле ui/model/api.
    files: ['./src/app/**'],
    rules: {
      'fsd/segments-by-purpose': 'off',
    },
  },
  {
    // Страницы переносятся по одной (этап 5), поэтому общие слайсы (entity проекта,
    // виджет оболочки, фичи) временно имеют одного потребителя, пока не собраны
    // остальные страницы. Эвристику «мало ссылок» для них глушим — это ожидаемо.
    files: ['./src/entities/**', './src/features/**', './src/widgets/**'],
    rules: {
      'fsd/insignificant-slice': 'off',
    },
  },
  {
    // Вне слоёв FSD: composition root и сгенерированные типы API.
    ignores: [
      './src/main.tsx',
      './src/vite-env.d.ts',
      './src/shared/api/schema.gen.ts',
    ],
  },
])
