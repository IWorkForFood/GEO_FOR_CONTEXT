import { useState } from 'react'

import { roleLabel, useChangePasswordMutation, useCurrentUserQuery } from '@/entities/user'
import { Alert, Avatar, Button, Card, Description, FieldError, Icon, Input, Label, PageHeader, Spinner, TextField } from '@/shared/ui'

function ChangePasswordForm({ login }: { login: string }) {
  const [oldPw, setOldPw] = useState('')
  const [newPw, setNewPw] = useState('')
  const [confirm, setConfirm] = useState('')
  const change = useChangePasswordMutation()
  const tooShort = newPw.length > 0 && newPw.length < 8
  const mismatch = confirm.length > 0 && newPw !== confirm
  const canSubmit = !!oldPw && newPw.length >= 8 && newPw === confirm && !change.isPending

  function submit() {
    if (!canSubmit) return
    change.mutate({ old_password: oldPw, new_password: newPw }, {
      onSuccess: () => {
        setOldPw('')
        setNewPw('')
        setConfirm('')
      },
    })
  }

  return (
    <form
      aria-label="Смена пароля"
      className="flex min-w-0 flex-col gap-4"
      onSubmit={(event) => { event.preventDefault(); submit() }}
      onInput={() => { if (change.isSuccess || change.isError) change.reset() }}
    >
      <input type="hidden" autoComplete="username" value={login} />
      <TextField value={oldPw} onChange={setOldPw} isDisabled={change.isPending}>
        <Label>Текущий пароль</Label>
        <Input type="password" autoComplete="current-password" className="h-11" />
      </TextField>
      <TextField value={newPw} onChange={setNewPw} isDisabled={change.isPending} isInvalid={tooShort}>
        <Label>Новый пароль</Label>
        <Input type="password" autoComplete="new-password" className="h-11" />
        {tooShort ? <FieldError>Введите не менее 8 символов.</FieldError> : <Description>Не менее 8 символов</Description>}
      </TextField>
      <TextField value={confirm} onChange={setConfirm} isDisabled={change.isPending} isInvalid={mismatch}>
        <Label>Повторите новый пароль</Label>
        <Input type="password" autoComplete="new-password" className="h-11" />
        {mismatch && <FieldError>Пароли не совпадают.</FieldError>}
      </TextField>
      {(change.isError || change.isSuccess) && (
        <Alert status={change.isError ? 'danger' : 'success'} role="status">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Description>{change.isError ? change.error.message : 'Пароль изменён.'}</Alert.Description>
          </Alert.Content>
        </Alert>
      )}
      <Button type="submit" className="mt-1 h-11 sm:self-start" isDisabled={!canSubmit}>
        {change.isPending && <Spinner size="sm" color="current" />}
        Сменить пароль
      </Button>
    </form>
  )
}

export function ProfilePage() {
  const { data: user, isPending, isError, refetch, isFetching } = useCurrentUserQuery()
  return (
    <div className="mx-auto w-full max-w-4xl">
      <PageHeader title="Мой профиль" />
      <div className="flex flex-col gap-4 px-4 py-6 sm:px-6 md:px-8">
        {isPending ? (
          <Spinner className="self-center" aria-label="Загрузка профиля" />
        ) : isError ? (
          <Alert status="danger">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Не удалось загрузить профиль</Alert.Title>
              <Button size="sm" variant="secondary" onPress={() => refetch()} isDisabled={isFetching}>Повторить</Button>
            </Alert.Content>
          </Alert>
        ) : (
          <>
            <Card className="flex-row items-center gap-4 rounded-2xl p-5 sm:p-6">
              <Avatar className="size-14 shrink-0" aria-hidden="true">
                <Avatar.Fallback className="bg-accent-soft text-xl font-bold text-accent">
                  {user.login.trim().charAt(0).toUpperCase()}
                </Avatar.Fallback>
              </Avatar>
              <Card.Header className="min-w-0 gap-1">
                <Card.Title className="break-all text-xl font-semibold">{user.login}</Card.Title>
                <Card.Description>{roleLabel(user.role_code)}</Card.Description>
              </Card.Header>
            </Card>
            {user.must_change_pw && (
              <Alert status="warning">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Title>Установите постоянный пароль</Alert.Title>
                  <Alert.Description>В поле «Текущий пароль» введите временный пароль, с которым вы вошли.</Alert.Description>
                </Alert.Content>
              </Alert>
            )}
            <Card className="grid items-start gap-5 rounded-2xl p-5 sm:grid-cols-[1fr_2fr] sm:p-6">
              <h2 className="flex items-center gap-2 text-base font-semibold">
                <Icon name="lock" className="text-accent" /> Смена пароля
              </h2>
              <ChangePasswordForm key={user.id} login={user.login} />
            </Card>
          </>
        )}
      </div>
    </div>
  )
}
