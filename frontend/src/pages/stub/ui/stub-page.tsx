import { EmptyState, Icon, PageHeader } from '@/shared/ui'
import type { IconName } from '@/shared/ui'

/**
 * Временная заглушка раздела: честно сообщает «в разработке», пока страница не
 * собрана на следующих шагах этапа 5. Держит навигацию сайдбара рабочей.
 */
export function StubPage({
  title,
  subtitle,
  icon = 'clipboard',
}: {
  title: string
  subtitle?: string
  icon?: IconName
}) {
  return (
    <div className="flex flex-col">
      <PageHeader title={title} description={subtitle} />
      <div className="px-4 py-6 sm:px-6 md:px-8">
        <div className="rounded-xl border border-border bg-surface">
          <EmptyState
            icon={<Icon name={icon} />}
            title="Раздел в разработке"
            description="Страница появится на следующих шагах переноса (этап 5)."
          />
        </div>
      </div>
    </div>
  )
}
