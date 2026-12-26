import { useState } from 'react'
import { useNavigate } from 'react-router'

import { CRS_LABEL, MODE_LABEL, type ProjectOverview } from '@/entities/project'
import { Button, Icon, Input, Label, Modal, Spinner, TextField } from '@/shared/ui'

import { useUpdateProjectHeader } from '../model/queries'

function EditProject({ project }: { project: ProjectOverview }) {
  const [open, setOpen] = useState(false)
  const [name, setName] = useState(project.name)
  const [site, setSite] = useState(project.site_name)
  const update = useUpdateProjectHeader(project.id)
  const dirty = name.trim() !== project.name || site.trim() !== project.site_name
  const canSubmit = !!name.trim() && dirty && !update.isPending

  return (
    <Modal isOpen={open} onOpenChange={(next) => {
      if (next) {
        setName(project.name)
        setSite(project.site_name)
        update.reset()
      }
      setOpen(next)
    }}>
      <Button variant="ghost" aria-label="Изменить проект" className="shrink-0 rounded-full bg-surface px-3">
        <Icon name="edit" size={17} /> <span className="hidden xl:inline">Изменить</span>
      </Button>
      <Modal.Backdrop>
        <Modal.Container>
          <Modal.Dialog className="max-w-md">
            <Modal.CloseTrigger />
            <Modal.Header><Modal.Heading>Изменить проект</Modal.Heading></Modal.Header>
            <Modal.Body>
              <form id="project-header" className="flex flex-col gap-4" onSubmit={(event) => {
                event.preventDefault()
                if (canSubmit) update.mutate({ name: name.trim(), site_name: site.trim() }, {
                  onSuccess: () => setOpen(false),
                })
              }}>
                <TextField value={name} onChange={setName} isRequired autoFocus>
                  <Label>Название проекта</Label>
                  <Input className="h-11" />
                </TextField>
                <TextField value={site} onChange={setSite}>
                  <Label>Участок</Label>
                  <Input className="h-11" />
                </TextField>
                {update.isError && <p role="alert" className="text-sm text-danger">{update.error.message}</p>}
              </form>
            </Modal.Body>
            <Modal.Footer>
              <Button variant="ghost" slot="close">Отмена</Button>
              <Button type="submit" form="project-header" isDisabled={!canSubmit}>
                {update.isPending && <Spinner size="sm" color="current" />}Сохранить
              </Button>
            </Modal.Footer>
          </Modal.Dialog>
        </Modal.Container>
      </Modal.Backdrop>
    </Modal>
  )
}

export function ProjectHeader({ project, panelOpen, onToggle }: {
  project: ProjectOverview
  panelOpen: boolean
  onToggle: () => void
}) {
  const navigate = useNavigate()
  const panelLabel = panelOpen ? 'Свернуть панель' : 'Открыть панель'
  return (
    <header className="flex shrink-0 items-center gap-2 pl-11 md:gap-3 md:pl-0">
      <Button isIconOnly variant="ghost" aria-label="К списку проектов" className="shrink-0 rounded-full bg-surface" onPress={() => navigate('/')}>
        <Icon name="chevronDown" className="rotate-90" />
      </Button>
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-lg font-bold tracking-tight text-foreground md:text-2xl" title={project.name}>{project.name}</h1>
        <p className="truncate text-xs text-muted md:text-sm">
          {[project.site_name, MODE_LABEL[project.mode], CRS_LABEL[project.crs]].filter(Boolean).join(' · ')}
        </p>
      </div>
      <EditProject project={project} />
      <Button aria-label={panelLabel} aria-expanded={panelOpen} variant="ghost" onPress={onToggle}
        className={`shrink-0 rounded-full px-3 ${panelOpen ? 'bg-accent-soft text-accent' : 'bg-surface'}`}>
        <Icon name="panel" size={18} /><span className="hidden lg:inline">Панель</span>
      </Button>
    </header>
  )
}
