import { Component, type ReactNode } from 'react'
import { useLang } from '@/lib/i18n'
import { Button } from './ui/button'
import { Card, CardContent } from './ui/card'

/**
 * Error boundary for route content.
 *
 * Before this existed, any render error in a page (e.g. reading a
 * field of an unexpected query payload) unmounted the whole app and
 * left a blank page until a manual reload (seen 2026-12-05 on the
 * Websites page). The boundary catches the error and shows a friendly
 * fallback with retry + reload instead.
 *
 * The class itself is i18n-free; the fallback UI is a hook component
 * that reads the current language. Pass `key={location.pathname}` at
 * the usage site so navigating to another route resets the boundary.
 */
export class ErrorBoundary extends Component<
  { children: ReactNode },
  { hasError: boolean }
> {
  state: { hasError: boolean } = { hasError: false }

  static getDerivedStateFromError(): { hasError: boolean } {
    return { hasError: true }
  }

  reset = () => {
    this.setState({ hasError: false })
  }

  render() {
    if (this.state.hasError) {
      return <CrashFallback onRetry={this.reset} />
    }
    return this.props.children
  }
}

function CrashFallback({ onRetry }: { onRetry: () => void }) {
  const { t } = useLang()
  return (
    <Card>
      <CardContent className="space-y-3 pt-6">
        <p className="font-medium">{t.crashTitle}</p>
        <p className="text-sm text-muted-foreground">{t.crashMessage}</p>
        <div className="flex flex-wrap gap-2">
          <Button onClick={onRetry}>{t.retry}</Button>
          <Button variant="outline" onClick={() => window.location.reload()}>
            {t.reloadPage}
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
