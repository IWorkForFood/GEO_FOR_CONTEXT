import { useState } from 'react'
import { useNavigate } from 'react-router'

import { ProjectCard, type ProjectOverview, useProjectsQuery } from '@/entities/project'
import { ProjectActionsMenu } from '@/features/project-zip'
import { Alert, Button, EmptyState, Icon, type IconName, PageHeader, SearchField, Spinner } from '@/shared/ui'

type Mode = ProjectOverview['mode']

const MODES: { value: Mode; label: string; icon: IconName }[] = [
  { value: 'geochemical', label: 'Геохимия', icon: 'flask' },
  { value: 'geological', label: 'Геология', icon: 'mountain' },
]

function ModeSwitch({ value, onChange }: { value: Mode; onChange: (mode: Mode) => void }) {
  return (
    <div role="radiogroup" aria-label="Тип проекта" className="grid grid-cols-2 rounded-full border border-border p-1">
      {MODES.map((item) => (
        <label
          key={item.value}
          className={`relative flex h-10 cursor-pointer items-center justify-center gap-2 rounded-full px-3 text-sm transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent sm:px-5 ${
            value === item.value
              ? 'bg-inverse font-semibold text-on-inverse'
              : 'font-medium text-muted hover:bg-surface hover:text-foreground'
          }`}
        >
          <input
            type="radio"
            name="project-mode"
            value={item.value}
            checked={value === item.value}
            onChange={() => onChange(item.value)}
            className="sr-only"
          />
          <Icon name={item.icon} size={18} />
          {item.label}
        </label>
      ))}
    </div>
  )
}

export function ProjectsPage() {
  const navigate = useNavigate()
  const [mode, setMode] = useState<Mode>('geochemical')
  const { data, isPending, isError, refetch, isFetching } = useProjectsQuery()
  const [queries, setQueries] = useState({ geochemical: '', geological: '' })
  const query = queries[mode].trim().toLowerCase()
  const projects = data?.filter((project) => project.mode === mode) ?? []
  const visibleProjects = projects.filter((project) => project.name.toLowerCase().includes(query))

  function setQuery(value: string) {
    setQueries((current) => ({ ...current, [mode]: value }))
  }

  function createProject() {
    navigate(`/wizard?type=${mode}`)
  }

  return (
    <div className="mx-auto w-full max-w-7xl">
      <PageHeader title="Проекты">
        <Button variant="ghost" className="h-11 text-accent" onPress={() => navigate('/intake')}>
          <Icon name="inbox" size={18} /> Приём данных
        </Button>
        <Button className="h-11" onPress={createProject}>
          <Icon name="plus" size={18} /> Создать проект
        </Button>
      </PageHeader>

      <div className="flex flex-col gap-5 px-4 py-6 sm:px-6 md:px-8">
        <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
          <ModeSwitch value={mode} onChange={setMode} />
          <SearchField
            aria-label="Поиск проекта по названию"
            className="min-w-0 sm:w-72"
            value={queries[mode]}
            onChange={setQuery}
          >
            <SearchField.Group className="h-11 rounded-full px-1">
              <SearchField.SearchIcon />
              <SearchField.Input placeholder="Поиск по названию" />
              <SearchField.ClearButton aria-label="Очистить поиск" />
            </SearchField.Group>
          </SearchField>
        </div>
        {isPending ? (
          <div className="flex items-center justify-center gap-3 py-24 text-muted">
            <Spinner color="accent" /> Загрузка проектов…
          </div>
        ) : isError ? (
          <Alert status="danger">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Не удалось загрузить проекты</Alert.Title>
              <Alert.Description>Проверьте соединение с сервером.</Alert.Description>
              <Button className="mt-2" size="sm" variant="secondary" onPress={() => refetch()} isDisabled={isFetching}>
                Повторить
              </Button>
            </Alert.Content>
          </Alert>
        ) : !visibleProjects.length ? (
          <div className="rounded-2xl bg-surface">
            <EmptyState
              icon={<Icon name={query ? 'search' : 'folder'} />}
              title={query ? 'Проекты не найдены' : data.length ? 'В этом разделе пока нет проектов' : 'Проектов нет'}
              description={query
                ? 'В этом разделе нет проектов с таким названием.'
                : 'Создайте проект или загрузите ZIP-пакет с телефона через «Приём данных».'}
            />
            <div className="flex justify-center pb-10">
              {query ? (
                <Button variant="secondary" onPress={() => setQuery('')}>Сбросить поиск</Button>
              ) : (
                <Button onPress={createProject}><Icon name="plus" size={16} /> Создать проект</Button>
              )}
            </div>
          </div>
        ) : (
          <section aria-label="Список проектов" className="flex flex-col gap-3">
            <p className="text-sm font-medium text-muted" aria-live="polite">
              {query ? `Найдено: ${visibleProjects.length} из ${projects.length}` : `Всего в разделе: ${projects.length}`}
            </p>
            {visibleProjects.map((project) => (
              <ProjectCard
                key={project.id}
                project={project}
                onOpen={() => navigate(`/projects/${project.id}`)}
                actions={<ProjectActionsMenu project={project} />}
              />
            ))}
          </section>
        )}
      </div>
    </div>
  )
}
