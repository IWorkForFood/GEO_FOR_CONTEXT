/**
 * Публичный API дизайн-системы приложения (DESIGN.md).
 *
 * Правило проекта: `@heroui/react` импортируется ТОЛЬКО здесь, в shared/ui.
 * Остальные слои берут компоненты из `@/shared/ui`. Тема GEO применяется к ним
 * через переопределённые CSS-переменные (app/styles/geo-theme.css). Нужного
 * компонента нет — добавить сюда и на страницу /ui-kit, затем использовать.
 */

// --- Примитивы и ввод ---
export {
  Button,
  Link,
  Separator,
  Surface,
  Spinner,
  Chip,
  Card,
  Alert,
  Tabs,
  // Поля ввода (составные, через dot-notation: TextField.* и т.д.)
  TextField,
  SearchField,
  Input,
  TextArea,
  Label,
  Description,
  FieldError,
  Select,
  ListBox,
  Checkbox,
  RadioGroup,
  Radio,
  Switch,
  ToggleButton,
  ToggleButtonGroup,
  Table,
  Modal,
  Tooltip,
  Popover,
  Dropdown,
  Avatar,
} from '@heroui/react'

// --- GEO-компоненты поверх дизайн-системы ---
export { Icon } from './icon'
export type { IconName } from './icon'
export { StatusPill } from './status-pill'
export type { StatusTone } from './status-pill'
export { EmptyState } from './empty-state'
export { PageHeader } from './page-header'
