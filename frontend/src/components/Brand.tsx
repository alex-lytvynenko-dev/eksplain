// The Art Deco lighthouse from the README, drawn as SVG.

export function Tower() {
  return (
    <>
      <path fill="#D9A441" d="M-34 -36L0 -78L34 -36Z" />
      <path stroke="#D9A441" strokeWidth="8" d="M0 -78V-104" />
      <rect x="-26" y="-36" width="52" height="62" fill="#F3D998" />
      <path stroke="#0E1B2E" strokeWidth="6" d="M-9 -36V26M9 -36V26" />
      <path fill="#D9A441" d="M-52 26H52V42H-52Z" />
      <path fill="#F9EFD8" d="M-36 42H36L58 290H-58Z" />
      <path
        fill="#D14B30"
        d="M-41.5 104L0 76L41.5 104L45.1 144L0 114L-45.1 144ZM-49.5 194L0 162L49.5 194L53 234L0 202L-53 234Z"
      />
      <path fill="#0E1B2E" d="M-13 290V262A13 13 0 0 1 13 262V290Z" />
      <path fill="#D9A441" d="M-82 290H82V308H-82Z" />
    </>
  )
}

const LETTERS: [number, string][] = [
  [0, 'M54 0H0V100H54M0 60H42'],
  [81, 'M0 0V100M56 0L2 62M22 40L58 100'],
  [166, 'M54 18C50 5 40 0 28 0C10 0 0 11 0 26C0 44 14 47 28 51C44 55 56 61 56 76C56 91 44 100 28 100C13 100 3 94 0 80'],
  [249, 'M0 100V0H26A30 30 0 0 1 26 60H0'],
  [332, 'M0 0V100H46'],
  [405, 'M0 100L34 0L68 100M12 68H56'],
  [500, 'M0 0V100'],
  [527, 'M0 100V0L60 100V0'],
]

export function Logo() {
  const letters = LETTERS.map(([x, d]) => <path key={x} transform={`translate(${x} 0)`} d={d} />)
  return (
    <span className="brand" role="img" aria-label="Eksplain">
      <svg viewBox="0 0 512 512" width="36" height="36" aria-hidden="true">
        <circle cx="256" cy="256" r="250" fill="#16294A" />
        <path fill="#F3D998" d="M256 158L20 76V204ZM256 158L492 76V204Z" />
        <g transform="translate(256 158) scale(0.94)">
          <Tower />
        </g>
        <circle cx="256" cy="256" r="240" fill="none" stroke="#D9A441" strokeWidth="20" />
      </svg>
      <svg viewBox="-9 -9 606 118" width="103" height="20" aria-hidden="true">
        <g fill="none" stroke="#F3D998" strokeWidth="15" strokeLinecap="square">
          {letters}
        </g>
        <g fill="none" stroke="#0A1424" strokeWidth="3" strokeLinecap="square">
          {letters}
        </g>
      </svg>
    </span>
  )
}

/** The lighthouse on its quay. The beam is off when there is nothing it can show. */
export function Lighthouse({ beam = true }: { beam?: boolean }) {
  return (
    <>
      {beam && (
        <svg className="beam" viewBox="0 0 900 260" preserveAspectRatio="none" aria-hidden="true">
          <path fill="#F3D998" opacity=".14" d="M900 57L0 0V260Z" />
          <path fill="#F3D998" opacity=".14" d="M900 57L0 90V210Z" />
        </svg>
      )}
      <svg viewBox="0 0 130 250" width="118" height="227" aria-hidden="true">
        <path fill="#0A1424" d="M0 250V232H14V214H116V232H130V250Z" />
        <path fill="none" stroke="#B98A37" strokeWidth="2" d="M0 232H14V214H116V232H130" />
        <g transform="translate(65 62) scale(0.5)">
          <Tower />
        </g>
      </svg>
    </>
  )
}
