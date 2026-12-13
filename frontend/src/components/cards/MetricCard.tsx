import React from 'react'

interface MetricCardProps {
  title: string
  value: string | number
  subtitle?: string
  highlight?: 'neutral' | 'success' | 'danger' | 'warning' | 'primary'
}

export const MetricCard: React.FC<MetricCardProps> = ({
  title,
  value,
  subtitle,
  highlight = 'neutral'
}) => {
  const highlightStyles = {
    neutral: 'text-text',
    success: 'text-success',
    danger: 'text-danger',
    warning: 'text-warning',
    primary: 'text-primary'
  }

  return (
    <div className="bg-surface border border-border p-4 rounded-lg flex flex-col justify-between transition-colors hover:border-surface-hover">
      <h3 className="text-xs font-medium text-text-muted mb-1.5 uppercase tracking-wider">{title}</h3>
      <div className="flex items-baseline gap-2">
        <span className={`text-xl font-bold font-mono tracking-tight ${highlightStyles[highlight]}`}>
          {value}
        </span>
        {subtitle && (
          <span className="text-[11px] text-text-muted font-medium">{subtitle}</span>
        )}
      </div>
    </div>
  )
}

export default MetricCard
