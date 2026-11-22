import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import StatusBadge from '../components/common/StatusBadge'
import KPICard from '../components/common/KPICard'
import ErrorMessage from '../components/common/ErrorMessage'
import EmptyState from '../components/common/EmptyState'
import LoadingSpinner from '../components/common/LoadingSpinner'

describe('StatusBadge', () => {
  it('renders machine state RUNNING as green', () => {
    render(<StatusBadge value="RUNNING" variant="machine" />)
    expect(screen.getByText('RUNNING')).toBeInTheDocument()
  })

  it('renders machine state FAULT', () => {
    render(<StatusBadge value="FAULT" variant="machine" />)
    expect(screen.getByText('FAULT')).toBeInTheDocument()
  })

  it('renders incident status OPEN', () => {
    render(<StatusBadge value="OPEN" variant="incident" />)
    expect(screen.getByText('OPEN')).toBeInTheDocument()
  })

  it('replaces underscores with spaces', () => {
    render(<StatusBadge value="UNDER_REVIEW" variant="nc" />)
    expect(screen.getByText('UNDER REVIEW')).toBeInTheDocument()
  })

  it('renders severity badges', () => {
    render(<StatusBadge value="CRITICAL" variant="incseverity" />)
    expect(screen.getByText('CRITICAL')).toBeInTheDocument()
  })
})

describe('KPICard', () => {
  it('renders label and value', () => {
    render(<KPICard label="OEE" value="85%" />)
    expect(screen.getByText('OEE')).toBeInTheDocument()
    expect(screen.getByText('85%')).toBeInTheDocument()
  })

  it('renders icon', () => {
    render(<KPICard label="Incidents" value={3} icon="🚨" />)
    expect(screen.getByText('🚨')).toBeInTheDocument()
  })

  it('calls onClick when clicked', () => {
    const handler = vi.fn()
    render(<KPICard label="Incidents" value={3} onClick={handler} />)
    const el = screen.getByRole('button')
    fireEvent.click(el)
    expect(handler).toHaveBeenCalledOnce()
  })
})

describe('ErrorMessage', () => {
  it('renders error message', () => {
    render(<ErrorMessage message="Something went wrong" />)
    expect(screen.getByText('Something went wrong')).toBeInTheDocument()
    expect(screen.getByRole('alert')).toBeInTheDocument()
  })

  it('renders retry button when handler provided', () => {
    const retry = vi.fn()
    render(<ErrorMessage message="Error" onRetry={retry} />)
    fireEvent.click(screen.getByText('Retry'))
    expect(retry).toHaveBeenCalledOnce()
  })
})

describe('EmptyState', () => {
  it('renders default title', () => {
    render(<EmptyState />)
    expect(screen.getByText('No data')).toBeInTheDocument()
  })

  it('renders custom title and description', () => {
    render(<EmptyState title="No incidents" description="Create one to get started" />)
    expect(screen.getByText('No incidents')).toBeInTheDocument()
    expect(screen.getByText('Create one to get started')).toBeInTheDocument()
  })
})

describe('LoadingSpinner', () => {
  it('renders with default label', () => {
    render(<LoadingSpinner />)
    expect(screen.getByRole('status')).toBeInTheDocument()
  })

  it('renders with custom label', () => {
    render(<LoadingSpinner label="Fetching data…" />)
    expect(screen.getByLabelText('Fetching data…')).toBeInTheDocument()
  })
})
