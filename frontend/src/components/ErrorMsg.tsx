import { AlertCircle } from 'lucide-react'

interface ErrorMsgProps {
  message: string
}

export default function ErrorMsg({ message }: ErrorMsgProps) {
  return (
    <div className="flex items-center gap-2 py-8 text-danger">
      <AlertCircle className="w-5 h-5" />
      <span>{message}</span>
    </div>
  )
}
