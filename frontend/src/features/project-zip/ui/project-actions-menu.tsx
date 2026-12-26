import { Dropdown, Icon, Spinner } from '@/shared/ui'

import { useDownloadProjectZip } from '../model/use-download-project-zip'

/** Имя файла ZIP из имени проекта (чистим недопустимые для файла символы). */
function zipFilename(name: string, id: string): string {
  const base = name.trim().replace(/[\\/:*?"<>|]+/g, '_').replace(/\s+/g, '_')
  return `${base || `project-${id}`}.zip`
}

/**
 * Контекстное меню действий над проектом (кнопка-троеточие). Пока одно действие —
 * «Скачать ZIP» (пакет проекта, format_v1). Останавливает всплытие клика, чтобы не
 * срабатывало открытие карточки проекта под меню.
 */
export function ProjectActionsMenu({ project }: { project: { id: string; name: string } }) {
  const download = useDownloadProjectZip()
  return (
    <span
      onClick={(e) => e.stopPropagation()}
      onPointerDown={(e) => e.stopPropagation()}
    >
      <Dropdown>
        <Dropdown.Trigger
          aria-label="Действия проекта"
          isDisabled={download.isPending}
          className="flex size-8 items-center justify-center rounded-lg text-muted outline-none transition hover:bg-surface-secondary hover:text-foreground data-[pressed]:bg-surface-secondary"
        >
          {download.isPending ? <Spinner size="sm" color="accent" /> : <Icon name="more" />}
        </Dropdown.Trigger>
        <Dropdown.Popover>
          <Dropdown.Menu
            onAction={(key) => {
              if (key === 'zip') {
                download.mutate({
                  projectId: project.id,
                  filename: zipFilename(project.name, project.id),
                })
              }
            }}
          >
            <Dropdown.Item id="zip" textValue="Скачать ZIP">
              <Icon name="download" size={16} />
              Скачать ZIP
            </Dropdown.Item>
          </Dropdown.Menu>
        </Dropdown.Popover>
      </Dropdown>
    </span>
  )
}
