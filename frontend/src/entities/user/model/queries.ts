import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiClient } from '@/shared/api'
import type { components } from '@/shared/api'

export type UserAccount = components['schemas']['UserDTO']
export type Device = components['schemas']['DeviceOut']
export type CreateUserRequest = components['schemas']['CreateUserRequest']
export type ChangePasswordRequest = components['schemas']['ChangePasswordRequest']
export type ResetPasswordRequest = components['schemas']['ResetPasswordRequest']

/** Сообщение из тела ошибки FastAPI (`detail`), иначе — запасной текст. */
function errorMessage(error: unknown, fallback: string): string {
  if (error && typeof error === 'object' && 'detail' in error) {
    const detail = (error as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
  }
  return fallback
}

/** Веб-пользователи с ролями (`GET /auth/users`). Доступно `user:read` (старший геолог). */
export function useUsersQuery() {
  return useQuery({
    queryKey: ['users'],
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/auth/users')
      if (error || !data) throw new Error('Не удалось загрузить пользователей')
      return data
    },
  })
}

/** Завести веб-пользователя с ролью (`POST /auth/users`). 409 — логин занят. */
export function useCreateUserMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: CreateUserRequest) => {
      const { data, error } = await apiClient.POST('/auth/users', { body })
      if (error || !data) {
        throw new Error(errorMessage(error, 'Не удалось создать учётку'))
      }
      return data
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['users'] }),
  })
}

/** Смена собственного пароля (`POST /auth/change-password`, 204). 400 — старый пароль неверен. */
export function useChangePasswordMutation() {
  const qc = useQueryClient()
  return useMutation({
    gcTime: 0,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['current-user'] })
      qc.invalidateQueries({ queryKey: ['users'] })
    },
    mutationFn: async (body: ChangePasswordRequest) => {
      const { error } = await apiClient.POST('/auth/change-password', { body })
      if (error) throw new Error(errorMessage(error, 'Не удалось сменить пароль'))
    },
  })
}

/**
 * Сброс пароля пользователя старшим геологом (`POST /auth/users/{id}/reset-password`, 204).
 * Ставит временный пароль + флаг обязательной смены; при следующем входе геолог сменит его.
 * Нужно право `user:reset_password` (старший геолог); 404 — пользователь не найден.
 */
export function useResetPasswordMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ userId, newPassword }: { userId: string; newPassword: string }) => {
      const { error } = await apiClient.POST('/auth/users/{user_id}/reset-password', {
        params: { path: { user_id: userId } },
        body: { new_password: newPassword },
      })
      if (error) throw new Error(errorMessage(error, 'Не удалось сбросить пароль'))
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['users'] }),
  })
}

/** Телефоны сервера с владельцами (`GET /auth/devices`). Доступно `device:read` (старший геолог). */
export function useDevicesQuery() {
  return useQuery({
    queryKey: ['devices'],
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/auth/devices')
      if (error || !data) throw new Error('Не удалось загрузить телефоны')
      return data
    },
  })
}

/**
 * Закрепить телефон за геологом (`PUT /auth/devices/{id}/owner`) или снять владельца
 * (`userId: null` → `DELETE`). Список обновляем и после отказа: телефон могли отозвать.
 */
export function useSetDeviceOwnerMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ deviceId, userId }: { deviceId: string; userId: string | null }) => {
      const params = { path: { device_id: deviceId } }
      const { error } = userId
        ? await apiClient.PUT('/auth/devices/{device_id}/owner', {
            params,
            body: { user_id: userId },
          })
        : await apiClient.DELETE('/auth/devices/{device_id}/owner', { params })
      if (error) throw new Error(errorMessage(error, 'Не удалось изменить владельца телефона'))
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ['devices'] }),
  })
}
