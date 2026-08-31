import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'

import { defaultScenario } from '@/features/designer/defaultScenario'

import { TemporalPatternBuilder } from './TemporalPatternBuilder'

afterEach(cleanup)

test('allows an applied temporal variation to be removed explicitly', () => {
  const scenario = structuredClone(defaultScenario)
  scenario.dynamic.parameter_schedules = [
    {
      target: 'channel.depolarizing_probability',
      profile: {
        kind: 'linear',
        start_s: 0,
        end_s: 0.001,
        start_value: 0,
        end_value: 0.05,
      },
    },
  ]
  const onChange = vi.fn()

  render(<TemporalPatternBuilder onChange={onChange} scenario={scenario} />)

  fireEvent.click(screen.getByRole('button', { name: 'Quitar variación' }))

  expect(onChange).toHaveBeenCalledOnce()
  expect(onChange).toHaveBeenCalledWith('dynamic.parameter_schedules', [])
})

