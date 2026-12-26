import * as maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { useEffect, useRef, useState } from 'react'

import { Button, Icon } from '@/shared/ui'

import { addStatusImages, LAYERS, projectStyle, terrainSource, type Basemap, type Overlay } from '../model/map-style'
import { LayerPicker } from './layer-picker'

maplibregl.setWorkerUrl(workerUrl)

export type ProjectGeoJson = {
  type: 'FeatureCollection'
  features: Array<{
    type: 'Feature'
    geometry: { type: string; coordinates: unknown }
    properties: Record<string, unknown>
  }>
}

const EMPTY: ProjectGeoJson = { type: 'FeatureCollection', features: [] }

function draw(map: maplibregl.Map, layer: string, features: ProjectGeoJson['features']) {
  const source = map.getSource(layer) as maplibregl.GeoJSONSource
  source.setData({ type: 'FeatureCollection', features } as GeoJSON.FeatureCollection)
}

function fit(map: maplibregl.Map, features: ProjectGeoJson['features'], duration: number) {
  const bounds = new maplibregl.LngLatBounds()
  function extend(c: unknown) {
    if (!Array.isArray(c)) return
    if (Number.isFinite(c[0]) && Number.isFinite(c[1])) bounds.extend([c[0], c[1]])
    else c.forEach(extend)
  }
  features.forEach((f) => extend(f.geometry.coordinates))
  const el = map.getContainer()
  if (bounds.isEmpty() || !el.clientHeight || !el.clientWidth) return
  const padding = Math.min(64, el.clientWidth / 5, el.clientHeight / 5)
  map.fitBounds(bounds, { padding, maxZoom: 16, duration })
}

/** Данные проекта не зависят от загрузки внешних тайлов: офлайн остаётся полевая схема. */
export function ProjectMap({
  geojson, routeGeojson, onSelectPoint, focusPointId, className,
  interactive = true, pickMode = false, onPickLocation,
}: {
  geojson: ProjectGeoJson | undefined
  routeGeojson?: ProjectGeoJson | null
  onSelectPoint?: (props: Record<string, unknown>) => void
  focusPointId?: string | null
  className?: string
  interactive?: boolean
  pickMode?: boolean
  onPickLocation?: (lngLat: { lng: number; lat: number }) => void
}) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [map, setMap] = useState<maplibregl.Map | null>(null)
  const [basemap, setBasemap] = useState<Basemap>(interactive ? 'satellite' : 'osm')
  const [layers, setLayers] = useState<Record<Overlay, boolean>>({
    contour: true, points: true, profiles: true, track: true, terrain: interactive,
  })
  const [failedSource, setFailedSource] = useState<string | null>(null)
  const [failedMap, setFailedMap] = useState(false)
  const project = geojson ?? EMPTY
  const route = routeGeojson ?? EMPTY
  const fitAll = () => {
    if (map) fit(map, [...project.features, ...route.features], 400)
  }

  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    let instance: maplibregl.Map
    try {
      instance = new maplibregl.Map({
        container: el, center: [60, 56], zoom: 3, interactive,
        attributionControl: { compact: true }, style: projectStyle(el),
      })
    } catch {
      // WebGL может быть недоступен на машине оператора.
      queueMicrotask(() => setFailedMap(true))
      return
    }
    instance.once('load', () => {
      addStatusImages(instance)
      setMap(instance)
    })
    instance.on('error', (event) => {
      const source = 'sourceId' in event ? event.sourceId : null
      if (source === 'satellite' || source === 'osm' || source === 'terrain') setFailedSource(source)
      else console.error(event.error)
    })
    const observer = new ResizeObserver(() => instance.resize())
    observer.observe(el)
    return () => {
      observer.disconnect()
      instance.remove()
    }
  }, [interactive])

  useEffect(() => {
    if (!map) return
    const byKind = (kind: string) => project.features.filter((f) => f.properties.kind === kind)
    draw(map, 'contour', byKind('contour'))
    draw(map, 'points', byKind('point'))
    draw(map, 'profiles', byKind('profile'))
  }, [map, project])

  useEffect(() => {
    if (!map) return
    draw(map, 'route-line', route.features.filter((f) => f.properties.kind === 'route'))
    draw(map, 'route-points', route.features.filter((f) => f.properties.kind === 'observation'))
  }, [map, route])

  // Не сбрасываем приближение при обновлении карточек, смене слоя и открытии панели.
  const previous = useRef<{ map: maplibregl.Map; route: ProjectGeoJson; contour?: unknown } | null>(null)
  useEffect(() => {
    if (!map) return
    const contour = project.features.find((f) => f.properties.kind === 'contour')?.geometry.coordinates
    const last = previous.current
    if (!project.features.length && !route.features.length) return
    if (last?.map !== map || last.contour !== contour || last.route !== route) {
      const selectedRoute = route.features.some((f) => f.properties.kind === 'route')
      fit(map, selectedRoute ? route.features : [...project.features, ...route.features], last ? 450 : 0)
      previous.current = { map, route, contour }
    }
  }, [map, project, route])

  useEffect(() => {
    if (!map) return
    const selected = focusPointId && (
      project.features.find((f) => f.properties.kind === 'point' && f.properties.id === focusPointId) ??
      route.features.find((f) => f.properties.kind === 'observation' && f.properties.id === focusPointId)
    )
    draw(map, 'selection', selected ? [selected] : [])
    const c = selected && selected.geometry.coordinates
    if (Array.isArray(c)) {
      map.flyTo({ center: [c[0], c[1]], zoom: Math.max(map.getZoom(), 16), duration: 600 })
    }
  }, [map, focusPointId, project, route])

  useEffect(() => {
    if (!map || !interactive) return
    const ids = ['points', 'route-points']
    const cursor = () => { map.getCanvas().style.cursor = pickMode ? 'crosshair' : '' }
    cursor()
    const enter = map.on('mouseenter', ids, () => {
      if (!pickMode) map.getCanvas().style.cursor = 'pointer'
    })
    const leave = map.on('mouseleave', ids, cursor)
    const click = map.on('click', (e) => {
      if (pickMode) {
        onPickLocation?.({ lng: e.lngLat.wrap().lng, lat: e.lngLat.lat })
        return
      }
      const point = map.queryRenderedFeatures(e.point, { layers: ids })[0]
      if (point) onSelectPoint?.(point.properties)
    })
    return () => { enter.unsubscribe(); leave.unsubscribe(); click.unsubscribe() }
  }, [map, interactive, pickMode, onPickLocation, onSelectPoint])

  useEffect(() => {
    if (!map) return
    for (const id of ['satellite', 'osm']) {
      map.setLayoutProperty(id, 'visibility', basemap === id ? 'visible' : 'none')
    }
  }, [map, basemap])

  useEffect(() => {
    if (!map) return
    for (const [key, ids] of Object.entries(LAYERS)) {
      for (const id of ids) {
        if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', layers[key as Overlay] ? 'visible' : 'none')
      }
    }
  }, [map, layers])

  useEffect(() => {
    if (!map || !layers.terrain || map.getLayer('terrain')) return
    let cancelled = false
    terrainSource().then((url) => {
      if (cancelled) return
      map.addSource('terrain', {
        type: 'vector', tiles: [url], minzoom: 9, maxzoom: 13,
        attribution: '<a href="https://registry.opendata.aws/terrain-tiles/">Mapzen Terrain Tiles</a>',
      })
      map.addLayer({
        id: 'terrain', source: 'terrain', 'source-layer': 'contours', type: 'line',
        paint: { 'line-color': getComputedStyle(map.getContainer()).getPropertyValue('--map-isoline').trim(), 'line-width': 1 },
      }, 'contour-fill')
    }).catch(() => { if (!cancelled) setFailedSource('terrain') })
    return () => { cancelled = true }
  }, [map, layers.terrain])

  return (
    <div className={`relative bg-[var(--map-base)] ${className ?? ''}`}>
      <div className="absolute inset-0">
        <div ref={containerRef} className="h-full w-full" />
      </div>
      {failedMap ? (
        <p role="alert" className="absolute inset-x-4 top-1/2 text-center text-sm text-muted">Не удалось открыть карту. Проверьте поддержку WebGL.</p>
      ) : interactive && map ? (
        <>
          <div className="absolute left-3 top-3 flex max-w-[75%] flex-col items-start gap-2">
            <LayerPicker
              basemap={basemap} layers={layers}
              onBasemap={(next) => { setFailedSource(null); setBasemap(next) }}
              onToggle={(key) => {
                if (key === 'terrain') setFailedSource(null)
                setLayers((v) => ({ ...v, [key]: !v[key] }))
              }}
            />
            {failedSource && (
              <span role="status" className="rounded-lg bg-surface px-3 py-2 text-xs text-muted shadow-[var(--geo-shadow-sm)]">
                {failedSource === 'terrain' ? 'Не все изолинии загружены' : 'Подложка загружена не полностью'}
              </span>
            )}
          </div>
          <div className="absolute right-3 top-1/2 flex -translate-y-1/2 flex-col gap-2">
            <Button isIconOnly aria-label="Приблизить" onPress={() => map.zoomIn()} className="map-tool"><Icon name="plus" /></Button>
            <Button isIconOnly aria-label="Отдалить" onPress={() => map.zoomOut()} className="map-tool"><Icon name="minus" /></Button>
            <Button isIconOnly aria-label="Показать участок целиком" onPress={fitAll} className="map-tool"><Icon name="fit" /></Button>
          </div>
        </>
      ) : null}
    </div>
  )
}
