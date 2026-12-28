/** A line drawing of a car that traces itself in on load (static under reduced motion). */
export function CarOutline({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 400 140"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      <path
       
        className="draw"
        d="M20 100h20c0-22 14-34 34-34s34 12 34 34h136c0-22 14-34 34-34s34 12 34 34h24c6 0 10-4 10-10V78c0-8-5-12-12-14l-60-10-46-30c-6-4-12-6-20-6H156c-8 0-14 3-20 8L98 56l-60 8c-8 1-14 6-14 14v12c0 6-1 10-4 10z"
      />
      <circle className="draw" cx="74" cy="100" r="22" />
      <circle className="draw" cx="278" cy="100" r="22" />
      <path className="draw" opacity=".5" d="M150 24l-24 30h140l-36-30z" />
    </svg>
  );
}
