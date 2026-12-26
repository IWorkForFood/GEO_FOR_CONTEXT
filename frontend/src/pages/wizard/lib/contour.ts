import * as turf from '@turf/turf'
import JSZip from 'jszip'

export type ContourKind = 'GPX' | 'KML' | 'KMZ'

export type ParsedContour = {
  /** Кольцо полигона [ [lon,lat], ... ], замкнутое. */
  ring: [number, number][]
  kind: ContourKind
  sourceName: string
  areaKm2: number
}

type LngLat = [number, number]

function closeRing(coords: LngLat[]): LngLat[] {
  if (coords.length < 3) throw new Error('В контуре меньше 3 вершин')
  const first = coords[0]
  const last = coords[coords.length - 1]
  if (first[0] !== last[0] || first[1] !== last[1]) coords.push([first[0], first[1]])
  return coords
}

function parseXmlDoc(xml: string): Document {
  const doc = new DOMParser().parseFromString(xml, 'application/xml')
  if (doc.querySelector('parsererror')) throw new Error('Битый XML-файл')
  return doc
}

function parseGpx(xml: string): LngLat[] {
  const doc = parseXmlDoc(xml)
  const pts = [...doc.querySelectorAll('trkpt,rtept')]
  if (pts.length < 3) throw new Error('В GPX мало точек')
  return closeRing(
    pts.map((e) => [Number(e.getAttribute('lon')), Number(e.getAttribute('lat'))] as LngLat),
  )
}

function parseKml(xml: string): LngLat[] {
  const doc = parseXmlDoc(xml)
  const node = doc.querySelector(
    'Polygon outerBoundaryIs LinearRing coordinates, LinearRing coordinates',
  )
  if (!node?.textContent) throw new Error('В KML нет <Polygon>')
  const coords = node.textContent
    .trim()
    .split(/\s+/)
    .map((s) => {
      const [lon, lat] = s.split(',').map(Number)
      return [lon, lat] as LngLat
    })
    .filter((c) => Number.isFinite(c[0]) && Number.isFinite(c[1]))
  return closeRing(coords)
}

/** Разобрать файл контура (GPX/KML/KMZ) в замкнутое кольцо + площадь. */
export async function parseContourFile(file: File): Promise<ParsedContour> {
  const lower = file.name.toLowerCase()
  let ring: LngLat[]
  let kind: ContourKind
  if (lower.endsWith('.kmz')) {
    const zip = await JSZip.loadAsync(file)
    const entry = Object.values(zip.files).find((f) => f.name.toLowerCase().endsWith('.kml'))
    if (!entry) throw new Error('В KMZ нет .kml')
    ring = parseKml(await entry.async('text'))
    kind = 'KMZ'
  } else if (lower.endsWith('.kml')) {
    ring = parseKml(await file.text())
    kind = 'KML'
  } else if (lower.endsWith('.gpx')) {
    ring = parseGpx(await file.text())
    kind = 'GPX'
  } else {
    throw new Error('Формат: GPX, KML или KMZ')
  }
  const feature = turf.polygon([ring])
  return { ring, kind, sourceName: file.name, areaKm2: turf.area(feature) / 1e6 }
}
