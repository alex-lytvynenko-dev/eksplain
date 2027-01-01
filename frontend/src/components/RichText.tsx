/** Text in which `backticks` mark code, as in the backend's messages. */
export function RichText({ text }: { text: string }) {
  return text.split('`').map((part, i) =>
    // eslint-disable-next-line react/no-array-index-key -- the parts never reorder
    i % 2 === 1 ? <code key={i}>{part}</code> : part,
  )
}
