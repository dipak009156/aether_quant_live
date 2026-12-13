import React, { Component, ErrorInfo, ReactNode } from 'react'

interface Props {
  children: ReactNode
}

interface State {
  hasError: boolean
  error: Error | null
}

export class ErrorBoundary extends Component<Props, State> {
  public state: State = {
    hasError: false,
    error: null
  }

  public static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error }
  }

  public componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error('Uncaught error caught by ErrorBoundary:', error, errorInfo)
  }

  public render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen w-full bg-[#08090B] text-[#F4F1E8] flex flex-col items-center justify-center p-6 text-center font-mono">
          <div className="w-16 h-16 rounded-full border border-[#D4AF37]/30 flex items-center justify-center text-[#D4AF37] text-2xl font-bold mb-4 shadow-[0_0_20px_rgba(212,175,55,0.15)]">
            !
          </div>
          <h2 className="text-base font-bold text-[#D4AF37] uppercase tracking-wider mb-2">
            AETHER ENGINE RECOVERY SHIELD
          </h2>
          <p className="text-xs text-[#9B9EA5] max-w-md mb-4">
            {this.state.error?.message || 'A render issue was intercepted.'}
          </p>
          <button
            onClick={() => {
              this.setState({ hasError: false, error: null })
              window.location.reload()
            }}
            className="px-4 py-2 bg-[#D4AF37] text-[#08090B] font-bold text-xs rounded hover:brightness-110 transition-all"
          >
            RELOAD APPLICATION
          </button>
        </div>
      )
    }

    return this.props.children
  }
}

export default ErrorBoundary
