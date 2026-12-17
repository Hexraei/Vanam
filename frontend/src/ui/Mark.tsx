/** The Vanam mark: a camera-trap lens set in a leaf. Decorative; the wordmark carries the name. */
export function Mark({ className = '' }: { className?: string }) {
  return (
    <svg aria-hidden viewBox="0 0 32 32" fill="none" className={className}>
      <path d="M16 2.5C8.5 6.5 4.5 12.5 4.5 18.5a11.5 11.5 0 0 0 23 0c0-6-4-12-11.5-16Z" fill="currentColor" />
      <circle cx="16" cy="18.5" r="5.5" fill="#151813" />
      <circle cx="16" cy="18.5" r="2.25" fill="currentColor" />
      <circle cx="18" cy="16.5" r="0.9" fill="#151813" />
    </svg>)
}
