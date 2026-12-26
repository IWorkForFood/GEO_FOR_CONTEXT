import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'

import { apiClient, queryClient, setToken } from '@/shared/api'
import { Alert, Button, Icon, Input, Label, Spinner, TextField } from '@/shared/ui'

/**
 * После входа с временным паролем открываем профиль, иначе — список проектов.
 */
export function LoginPage() {
  const navigate = useNavigate()
  const [login, setLogin] = useState('')
  const [password, setPassword] = useState('')

  const loginMutation = useMutation({
    mutationFn: async (vars: { login: string; password: string }) => {
      const { data, error } = await apiClient.POST('/auth/login', { body: vars })
      if (error || !data) throw new Error('Неверный логин или пароль')
      return data
    },
    onSuccess: (data) => {
      queryClient.clear()
      setToken(data.access_token)
      navigate(data.must_change_pw ? '/profile' : '/', { replace: true })
    },
  })

  const canSubmit = login.trim().length > 0 && password.length > 0

  return (
    <main className="flex min-h-dvh items-center justify-center bg-background p-6">
      <form
        className="flex w-full max-w-sm flex-col gap-5 rounded-2xl bg-surface p-6 sm:p-8"
        onSubmit={(e) => {
          e.preventDefault()
          if (canSubmit) loginMutation.mutate({ login, password })
        }}
      >
        <div className="flex flex-col items-center gap-2 text-center">
          <div className="flex size-12 items-center justify-center rounded-xl bg-accent text-accent-foreground">
            <Icon name="mountain" size={30} />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">GEO · Полевой сервер</h1>
          <p className="text-sm text-muted">Вход в учётную запись</p>
        </div>

        <TextField value={login} onChange={setLogin} autoFocus>
          <Label>Логин</Label>
          <Input placeholder="glavgeolog" autoComplete="username" />
        </TextField>

        <TextField value={password} onChange={setPassword}>
          <Label>Пароль</Label>
          <Input type="password" autoComplete="current-password" />
        </TextField>

        {loginMutation.isError ? (
          <Alert status="danger">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Не удалось войти</Alert.Title>
              <Alert.Description>{loginMutation.error.message}</Alert.Description>
            </Alert.Content>
          </Alert>
        ) : null}

        <Button type="submit" isDisabled={!canSubmit || loginMutation.isPending}>
          {loginMutation.isPending ? <Spinner size="sm" color="current" /> : null}
          Войти
        </Button>
      </form>
    </main>
  )
}
