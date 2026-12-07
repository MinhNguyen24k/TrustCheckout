import { MessageCircle, Send, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { chatApi, toApiError } from '@/lib/api'
import { useLang } from '@/lib/i18n'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'

interface ChatMessage {
  role: 'user' | 'bot'
  text: string
  sources?: string[]
  source?: 'gemini' | 'rule_based'
}

/** Shared message list + input. The caller owns sending. */
function ChatBox({
  messages,
  onSend,
  sending,
  suggested,
  placeholder,
}: {
  messages: ChatMessage[]
  onSend: (text: string) => void
  sending: boolean
  suggested: string[]
  placeholder: string
}) {
  const { t } = useLang()
  const [draft, setDraft] = useState('')
  // The suggestion chips appear when the input gains focus (and it is
  // empty). The blur hides them after a short delay so a click on a
  // chip still lands before the list disappears.
  const [inputFocused, setInputFocused] = useState(false)
  const blurTimer = useRef<number | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending])

  useEffect(
    () => () => {
      if (blurTimer.current !== null) window.clearTimeout(blurTimer.current)
    },
    [],
  )

  const handleFocus = () => {
    if (blurTimer.current !== null) window.clearTimeout(blurTimer.current)
    setInputFocused(true)
  }

  const handleBlur = () => {
    blurTimer.current = window.setTimeout(() => setInputFocused(false), 150)
  }

  const send = () => {
    const text = draft.trim()
    if (!text || sending) return
    setDraft('')
    onSend(text)
  }

  const showSuggested =
    suggested.length > 0 &&
    draft.trim() === '' &&
    (messages.length === 0 || inputFocused)

  return (
    <div className="flex flex-col gap-3">
      <div className="flex max-h-80 flex-col gap-2 overflow-y-auto pr-1">
        {messages.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t.chatSuggested}</p>
        ) : null}
        {messages.map((m, i) => (
          <div
            key={i}
            className={
              m.role === 'user'
                ? 'ml-8 rounded-lg bg-primary px-3 py-2 text-sm text-primary-foreground'
                : 'mr-8 whitespace-pre-line rounded-lg bg-muted px-3 py-2 text-sm'
            }
          >
            {m.text}
            {m.role === 'bot' &&
            (m.source === 'gemini' || (m.sources && m.sources.length > 0)) ? (
              <div className="mt-1 flex flex-wrap items-center gap-x-2 text-xs opacity-70">
                {m.source === 'gemini' ? <span>{t.chatAiLabel}</span> : null}
                {m.sources && m.sources.length > 0 ? (
                  <span>
                    {t.chatSources}: {m.sources.join(', ')}
                  </span>
                ) : null}
              </div>
            ) : null}
          </div>
        ))}
        {sending ? (
          <div className="mr-8 rounded-lg bg-muted px-3 py-2 text-sm text-muted-foreground">
            {t.chatThinking}
          </div>
        ) : null}
        <div ref={bottomRef} />
      </div>
      {showSuggested ? (
        <div className="flex flex-wrap gap-2">
          {suggested.map((q) => (
            <Button
              key={q}
              variant="outline"
              size="sm"
              disabled={sending}
              onClick={() => onSend(q)}
            >
              {q}
            </Button>
          ))}
        </div>
      ) : null}
      <div className="flex gap-2">
        <Input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onFocus={handleFocus}
          onBlur={handleBlur}
          onKeyDown={(e) => {
            if (e.key === 'Enter') send()
          }}
          placeholder={placeholder}
          disabled={sending}
        />
        <Button onClick={send} disabled={sending || !draft.trim()} size="icon" title={t.chatSend}>
          <Send className="h-4 w-4" />
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        {t.chatContact}{' '}
        <a
          href="tel:0355359297"
          className="font-medium text-foreground underline-offset-2 hover:underline"
        >
          0355359297
        </a>
        {' · '}
        <a
          href="https://zalo.me/0355359297"
          target="_blank"
          rel="noreferrer"
          className="font-medium text-foreground underline-offset-2 hover:underline"
        >
          Zalo
        </a>
      </p>
    </div>
  )
}

/** The suggestions the landing widget shows (in this order). Every
 * question must be one the public bot can actually answer — see
 * test_public_suggested_questions_*_are_answerable. */
const PUBLIC_SUGGESTION_IDS = [
  'what-is',
  'pricing',
  'payment',
  'risk',
  'getting-started',
  'verification',
]

/** Public sales chatbot: floating widget on the landing page. */
export function PublicChatWidget() {
  const { t, lang } = useLang()
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [suggested, setSuggested] = useState<string[]>([])
  const [sending, setSending] = useState(false)

  useEffect(() => {
    if (!open || suggested.length > 0) return
    void chatApi
      .publicTopics(lang)
      .then((topics) =>
        setSuggested(
          PUBLIC_SUGGESTION_IDS.map(
            (id) => topics.find((tp) => tp.id === id)?.sample_question,
          ).filter((q): q is string => Boolean(q)),
        ),
      )
      .catch(() => setSuggested([]))
  }, [open, lang, suggested.length])

  const send = async (text: string) => {
    setMessages((prev) => [...prev, { role: 'user', text }])
    setSending(true)
    try {
      const reply = await chatApi.publicChat(text, lang)
      setMessages((prev) => [
        ...prev,
        {
          role: 'bot',
          text: reply.answer,
          sources: reply.sources,
          source: reply.source,
        },
      ])
    } catch (err) {
      const apiErr = toApiError(err)
      setMessages((prev) => [
        ...prev,
        { role: 'bot', text: `${t.error}: ${apiErr.message}` },
      ])
    } finally {
      setSending(false)
    }
  }

  if (!open) {
    return (
      <Button
        className="fixed bottom-6 right-6 z-50 h-12 w-12 rounded-full shadow-lg"
        size="icon"
        onClick={() => setOpen(true)}
        title={t.chatSalesTitle}
      >
        <MessageCircle className="h-5 w-5" />
      </Button>
    )
  }

  return (
    <Card className="fixed bottom-6 right-6 z-50 w-[min(92vw,24rem)] shadow-lg">
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
        <CardTitle className="text-base">{t.chatSalesTitle}</CardTitle>
        <Button variant="ghost" size="icon" onClick={() => setOpen(false)} title={t.chatClose}>
          <X className="h-4 w-4" />
        </Button>
      </CardHeader>
      <CardContent>
        <p className="mb-3 text-xs text-muted-foreground">{t.chatSalesBotNote}</p>
        <ChatBox
          messages={messages}
          onSend={(text) => void send(text)}
          sending={sending}
          suggested={suggested}
          placeholder={t.chatPlaceholder}
        />
      </CardContent>
    </Card>
  )
}

/** Authenticated product assistant: dialog panel inside the app. */
export function AssistantPanel({
  orgId,
  open,
  onOpenChange,
}: {
  orgId: string | null
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const { t, lang } = useLang()
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [sending, setSending] = useState(false)

  const send = async (text: string) => {
    if (!orgId) return
    setMessages((prev) => [...prev, { role: 'user', text }])
    setSending(true)
    try {
      const reply = await chatApi.assistantChat(orgId, text, lang)
      setMessages((prev) => [
        ...prev,
        {
          role: 'bot',
          text: reply.answer,
          sources: reply.sources,
          source: reply.source,
        },
      ])
    } catch (err) {
      const apiErr = toApiError(err)
      setMessages((prev) => [
        ...prev,
        { role: 'bot', text: `${t.error}: ${apiErr.message}` },
      ])
    } finally {
      setSending(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>{t.chatAssistant}</DialogTitle>
          <DialogDescription>{t.chatAssistantBotNote}</DialogDescription>
        </DialogHeader>
        {orgId ? (
          <ChatBox
            messages={messages}
            onSend={(text) => void send(text)}
            sending={sending}
            suggested={
              lang === 'vi'
                ? [
                    'Tôi có bao nhiêu phát hiện?',
                    'Điểm TRS của tôi là bao nhiêu?',
                    'Bước nào làm mất nhiều khách nhất?',
                    'Các khuyến nghị hàng đầu của tôi là gì?',
                    'Gói hiện tại của tôi là gì?',
                    'Tôi có bao nhiêu website?',
                  ]
                : [
                    'How many findings do I have?',
                    'What is my TRS score?',
                    'Which step loses the most customers?',
                    'What are my top recommendations?',
                    'What is my current plan?',
                    'How many websites do I have?',
                  ]
            }
            placeholder={t.chatPlaceholder}
          />
        ) : (
          <p className="text-sm text-muted-foreground">{t.noOrganization}</p>
        )}
      </DialogContent>
    </Dialog>
  )
}
