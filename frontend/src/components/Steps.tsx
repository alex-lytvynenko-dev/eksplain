import type { Step } from '../lib/problems'
import { Command } from './Command'
import { RichText } from './RichText'

export function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol className="steps">
      {steps.map((step) => (
        <li key={step.text}>
          <p>
            <RichText text={step.text} />
          </p>
          {step.command && <Command text={step.command} />}
        </li>
      ))}
    </ol>
  )
}
