import { useCallback, useState } from 'react'

import { Modal, Spinner } from '@/shared/ui'

import { usePhoto } from '../model/queries'

type Photo = { name: string; sha256: string }

function isPhoto(value: unknown): value is Photo {
  return !!value && typeof value === 'object' &&
    'name' in value && typeof value.name === 'string' &&
    'sha256' in value && typeof value.sha256 === 'string' && /^[a-f0-9]{64}$/.test(value.sha256)
}

function PhotoPreview({ photo }: { photo: Photo }) {
  const { data, isPending } = usePhoto(photo.sha256)
  const [open, setOpen] = useState(false)
  const [failed, setFailed] = useState(false)
  const showImage = useCallback((image: HTMLImageElement | null) => {
    if (!image || !data) return
    const url = URL.createObjectURL(data)
    image.src = url
    return () => URL.revokeObjectURL(url)
  }, [data])

  if (isPending) return <Spinner size="sm" color="accent" />
  if (!data || failed) {
    return <p className="break-words text-sm text-muted">Снимок «{photo.name}» недоступен.</p>
  }
  return (
    <>
      <button type="button" className="cursor-zoom-in" onClick={() => setOpen(true)}>
        <img ref={showImage} alt={photo.name} onError={() => setFailed(true)}
          className="h-32 w-full rounded-lg object-cover" />
      </button>
      <Modal isOpen={open} onOpenChange={setOpen}>
        <Modal.Backdrop>
          <Modal.Container>
            <Modal.Dialog className="max-w-4xl">
              <Modal.CloseTrigger />
              <Modal.Header><Modal.Heading className="break-all">{photo.name}</Modal.Heading></Modal.Header>
              <Modal.Body>
                <img ref={showImage} alt={photo.name} className="max-h-[75dvh] w-full object-contain" />
              </Modal.Body>
            </Modal.Dialog>
          </Modal.Container>
        </Modal.Backdrop>
      </Modal>
    </>
  )
}

export function PointPhotos({ photos }: { photos: unknown }) {
  const items = Array.isArray(photos) ? photos.filter(isPhoto) : []
  if (!items.length) return null
  return (
    <section className="flex flex-col gap-2">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">Фотографии ({items.length})</h3>
      <div className="grid grid-cols-2 gap-2">
        {items.map((photo, i) => <PhotoPreview key={`${photo.sha256}-${i}`} photo={photo} />)}
      </div>
    </section>
  )
}
