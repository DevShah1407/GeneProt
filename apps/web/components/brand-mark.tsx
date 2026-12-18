export function BrandMark({size = 34}: {size?: number}) {
  return (
    <svg
      aria-hidden="true"
      className="brand-mark"
      height={size}
      viewBox="0 0 40 40"
      width={size}
    >
      <rect height="37" width="37" x="1.5" y="1.5" />
      <path d="M11 9v22M29 9v22M11 14h9l9 6M11 26h9l9-6" />
      <circle cx="20" cy="20" r="2.2" />
    </svg>
  );
}

export function BrandLockup() {
  return (
    <span className="brand-lockup">
      <BrandMark />
      <span>
        <strong>GeneProt</strong>
        <small>Evidence register</small>
      </span>
    </span>
  );
}
