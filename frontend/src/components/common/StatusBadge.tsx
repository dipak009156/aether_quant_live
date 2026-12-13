import React from 'react'

interface StatusBadgeProps {
  status: 'success' | 'danger' | 'warning' | 'neutral' | 'primary'
  text: string
  pulse?: boolean
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({ status, text, pulse = false }) => {
  const styles = {
    success: 'bg-success/10 text-success border-success/30',
    danger: 'bg-danger/10 text-danger border-danger/30',
    warning: 'bg-warning/10 text-warning border-warning/30',
    neutral: 'bg-surface text-text-muted border-border',
    primary: 'bg-primary/10 text-primary border-primary/30',
  }

  const dotColors = {
    success: 'bg-success',
    danger: 'bg-danger',
    warning: 'bg-warning',
    neutral: 'bg-text-muted',
    primary: 'bg-primary'
  }

  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-semibold font-mono border ${styles[status]}`}>
      {pulse ? (
        <span className={`w-1.5 h-1.5 rounded-full ${dotColors[status]} animate-pulse`}></span>
      ) : (
        <span className={`w-1.5 h-1.5 rounded-full ${dotColors[status]}`}></span>
      )}
      {text}
    </span>
  )
}

export default StatusBadge
