import * as turf from '@turf/turf'

export type GridParams = {
  profileStepM: number
  picketStepM: number
  azimuthDeg: number
  /** Стартовая точка [lon, lat]. */
  start: [number, number]
}

export type NetworkPoint = {
  lon: number
  lat: number
  profileNo: number
  picketNo: number
  name: string
}

/**
 * Построить регулярную сеть точек внутри контура (портировано из wizard.js).
 * Профили вдоль азимута с шагом `profileStepM`, пикеты поперёк с шагом `picketStepM`;
 * оставляем только точки внутри контура (turf.booleanPointInPolygon). Имя точки —
 * `PREFIX-профиль-пикет`.
 */
export function generateNetwork(
  ring: [number, number][],
  grid: GridParams,
  prefix: string,
): NetworkPoint[] {
  const contour = turf.polygon([ring])
  const center = turf.center(contour)
  const bbox = turf.bbox(contour)
  const diagKm =
    turf.distance([bbox[0], bbox[1]], [bbox[2], bbox[3]], { units: 'kilometers' }) * 1.4
  const psKm = grid.profileStepM / 1000
  const pkKm = grid.picketStepM / 1000
  const perp = (grid.azimuthDeg + 90) % 360
  const nP = Math.ceil(diagKm / psKm)
  const nK = Math.ceil(diagKm / pkKm)
  const points: NetworkPoint[] = []
  let profileNo = 1

  for (let i = -Math.floor(nP / 2); i <= Math.floor(nP / 2); i++) {
    const off = i * psKm
    const origin =
      off === 0
        ? center
        : turf.destination(center, Math.abs(off), off > 0 ? perp : (perp + 180) % 360)
    let picketNo = 1
    let has = false
    for (let j = -Math.floor(nK / 2); j <= Math.floor(nK / 2); j++) {
      const al = j * pkKm
      const pt =
        al === 0
          ? origin
          : turf.destination(
              origin,
              Math.abs(al),
              al > 0 ? grid.azimuthDeg : (grid.azimuthDeg + 180) % 360,
            )
      if (turf.booleanPointInPolygon(pt, contour)) {
        has = true
        const [lon, lat] = pt.geometry.coordinates as [number, number]
        points.push({
          lon,
          lat,
          profileNo,
          picketNo,
          name: `${prefix}-${String(profileNo).padStart(3, '0')}-${String(picketNo).padStart(3, '0')}`,
        })
        picketNo++
      }
    }
    if (has) profileNo++
  }
  return points
}

export function areaKm2(ring: [number, number][]): number {
  return turf.area(turf.polygon([ring])) / 1e6
}
