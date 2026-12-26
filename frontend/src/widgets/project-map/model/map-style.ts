import { addProtocol, type Map as GeoMap, type MapOptions } from 'maplibre-gl'

type Style = Exclude<MapOptions['style'], string | undefined>
type Layer = Style['layers'][number]

export const BASEMAPS = { satellite: 'Спутник', osm: 'Схема', plain: 'Без подложки' }
export const OVERLAYS = {
  contour: 'Контур участка', profiles: 'Сеть профилей', points: 'Точки',
  track: 'Трек маршрута', terrain: 'Изолинии рельефа',
}
export type Basemap = keyof typeof BASEMAPS
export type Overlay = keyof typeof OVERLAYS
export const LAYERS = {
  contour: ['contour-fill', 'contour-casing', 'contour-line'],
  profiles: ['profiles'],
  points: ['points', 'route-points', 'points-icons', 'route-points-icons', 'selection'],
  track: ['route-line'],
  terrain: ['terrain'],
}

// Та же проекция и порядок /z/y/x, что в SatelliteTiles мобильного приложения.
const satellite = 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg'
const credit = '<a href="https://cloudless.eox.at">EOxCloudless</a> by <a href="https://eox.at">EOX IT Services GmbH</a> (Contains modified Copernicus Sentinel data 2016) · <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>'
const empty = { type: 'FeatureCollection' as const, features: [] }

export function projectStyle(el: HTMLElement): Style {
  const theme = getComputedStyle(el)
  const color = (token: string) => theme.getPropertyValue(`--${token}`).trim()
  const white = color('surface')
  const black = color('map-ink')
  const blue = color('map-profile')
  const pointLayers = (id: 'points' | 'route-points'): Layer[] => [
    {
      id, source: id, type: 'circle',
      paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 12, 4, 16, 10],
        'circle-stroke-width': ['interpolate', ['linear'], ['zoom'], 12, 1, 16, 3],
        'circle-stroke-color': white,
        'circle-color': ['match', ['get', 'status'],
          'in_progress', blue, 'sampled', color('pt-sampled'), 'not_sampled', color('pt-impossible'),
          id === 'route-points' ? blue : color('pt-projected')],
      },
    },
    {
      id: `${id}-icons`, source: id, type: 'symbol', minzoom: 15,
      filter: ['in', 'status', 'sampled', 'not_sampled'],
      layout: {
        'icon-image': ['match', ['get', 'status'], 'sampled', 'sampled', 'not_sampled'],
        'icon-allow-overlap': true, 'icon-ignore-placement': true,
      },
    },
  ]
  return {
    version: 8,
    sources: {
      satellite: { type: 'raster', tiles: [satellite], tileSize: 256, maxzoom: 14, attribution: credit },
      osm: {
        type: 'raster', tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'], tileSize: 256,
        maxzoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      },
      contour: { type: 'geojson', data: empty },
      profiles: { type: 'geojson', data: empty },
      points: { type: 'geojson', data: empty },
      'route-line': { type: 'geojson', data: empty },
      'route-points': { type: 'geojson', data: empty },
      selection: { type: 'geojson', data: empty },
    },
    layers: [
      { id: 'base', type: 'background', paint: { 'background-color': color('map-base') } },
      { id: 'satellite', source: 'satellite', type: 'raster', layout: { visibility: 'none' } },
      { id: 'osm', source: 'osm', type: 'raster', layout: { visibility: 'none' } },
      { id: 'contour-fill', source: 'contour', type: 'fill', paint: { 'fill-color': color('map-forest'), 'fill-opacity': 0.15 } },
      { id: 'contour-casing', source: 'contour', type: 'line', paint: { 'line-color': white, 'line-width': 4, 'line-opacity': 0.7 } },
      { id: 'contour-line', source: 'contour', type: 'line', paint: { 'line-color': black, 'line-width': 2, 'line-dasharray': [3, 2] } },
      { id: 'profiles', source: 'profiles', type: 'line', paint: { 'line-color': blue, 'line-width': 2, 'line-opacity': 0.65 } },
      { id: 'route-line', source: 'route-line', type: 'line', paint: { 'line-color': color('map-track'), 'line-width': 3 } },
      ...pointLayers('points'),
      ...pointLayers('route-points'),
      { id: 'selection', source: 'selection', type: 'circle', paint: {
        'circle-color': 'transparent', 'circle-radius': 15, 'circle-stroke-width': 3, 'circle-stroke-color': black,
      } },
    ],
  }
}

/** Локальные знаки статусов не требуют сервера шрифтов или спрайтов. */
export function addStatusImages(map: GeoMap) {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 28
  const ctx = canvas.getContext('2d', { willReadFrequently: true })!
  const theme = getComputedStyle(map.getContainer())
  ctx.lineWidth = 4
  ctx.lineJoin = ctx.lineCap = 'round'
  for (const [status, token, path] of [
    ['sampled', '--map-ink', 'M4 14 L11 21 L24 7'],
    ['not_sampled', '--surface', 'M6 6 L22 22 M6 22 L22 6'],
  ]) {
    ctx.clearRect(0, 0, 28, 28)
    ctx.strokeStyle = theme.getPropertyValue(token).trim()
    ctx.stroke(new Path2D(path))
    map.addImage(status, ctx.getImageData(0, 0, 28, 28), { pixelRatio: 2 })
  }
}

// Протокол и кэш высот общие для всех открываемых проектов. Расчёт — в worker.
let terrainUrl: string | undefined
export async function terrainSource() {
  const { default: contour } = await import('maplibre-contour')
  if (!terrainUrl) {
    const dem = new contour.DemSource({
      url: 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png',
      encoding: 'terrarium', maxzoom: 13, worker: true,
    })
    addProtocol(dem.contourProtocolId, (request, controller) => dem.contourProtocolV4({ url: request.url }, controller))
    terrainUrl = dem.contourProtocolUrl({
      thresholds: { 9: 320, 10: 160, 11: 80, 12: 40, 13: 20 }, contourLayer: 'contours',
    })
  }
  return terrainUrl
}
