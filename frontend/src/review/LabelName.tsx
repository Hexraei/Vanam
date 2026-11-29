import type { LabelView } from '../api/types'

/** Common name, with the scientific name below in italics; unmapped labels show the raw string. */
export function LabelName({ label }: { label: LabelView }) {
  if (!label.common) return <span>{label.raw}</span>
  return (
    <span className="flex flex-col">
      <span>{label.common}</span>
      {label.scientific && <span className="text-sm italic text-muted">{label.scientific}</span>}
    </span>)
}
