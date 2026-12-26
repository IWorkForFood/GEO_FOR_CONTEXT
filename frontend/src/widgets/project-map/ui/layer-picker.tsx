import { Button, Checkbox, Icon, Label, Popover, Radio, RadioGroup } from '@/shared/ui'

import { BASEMAPS, OVERLAYS, type Basemap, type Overlay } from '../model/map-style'

export function LayerPicker({ basemap, layers, onBasemap, onToggle }: {
  basemap: Basemap
  layers: Record<Overlay, boolean>
  onBasemap: (value: Basemap) => void
  onToggle: (key: Overlay) => void
}) {
  return (
    <Popover>
      <Button className="map-tool px-4" aria-label="Слои карты">
        <Icon name="layers" size={18} /> Слои <Icon name="chevronDown" size={16} />
      </Button>
      <Popover.Content placement="bottom start" className="w-64 max-w-full">
        <Popover.Dialog className="flex flex-col gap-3 p-4">
          <Popover.Heading className="text-base font-semibold">Слои карты</Popover.Heading>
          <RadioGroup value={basemap} onChange={(v) => onBasemap(v as Basemap)} className="gap-2.5">
            <Label>Подложка</Label>
            {Object.entries(BASEMAPS).map(([id, title]) => (
              <Radio key={id} value={id}>
                <Radio.Content>
                  <Radio.Control><Radio.Indicator /></Radio.Control>
                  {title}
                </Radio.Content>
              </Radio>
            ))}
          </RadioGroup>
          <div className="flex flex-col gap-2.5 border-t border-border pt-3">
            {(Object.keys(OVERLAYS) as Overlay[]).map((key) => (
              <Checkbox key={key} isSelected={layers[key]} onChange={() => onToggle(key)}>
                <Checkbox.Content>
                  <Checkbox.Control><Checkbox.Indicator /></Checkbox.Control>
                  {OVERLAYS[key]}
                </Checkbox.Content>
              </Checkbox>
            ))}
          </div>
        </Popover.Dialog>
      </Popover.Content>
    </Popover>
  )
}
