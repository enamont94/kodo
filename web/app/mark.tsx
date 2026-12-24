/** The Kodo mark, traced from the original logo so it follows the theme. */
export function Mark({ size = 24, live }: { size?: number; live?: boolean }) {
  return (
    <svg
      className={"mark" + (live ? " live" : "")}
      width={size}
      height={size}
      viewBox="-14 0 526 526"
      aria-hidden="true"
    >
      <path
        fill="currentColor"
        d="M48 20h73a40 40 0 0 1 40 40v85L54 252q-23 27 0 54l108 107v60a40 40 0 0 1-40 40H48a40 40 0 0 1-40-40V60a40 40 0 0 1 40-40Z"
      />
      <path
        fill="#ff6500"
        d="M281 82h74v44q-6-1-11 4L210 264q-5 6 0 12l134 134q5 5 11 4v56h-80q-14 0-24-10L90 300q-15-21 0-41L252 93q12-11 29-11Z"
      />
      <path
        className="nodes"
        fill="#ff6500"
        fillRule="evenodd"
        d="M417 6a75 75 0 1 1 0 150 75 75 0 0 1 0-150Zm0 44a31 31 0 1 0 0 62 31 31 0 0 0 0-62Zm1 323a74 74 0 1 1 0 148 74 74 0 0 1 0-148Zm0 43a31 31 0 1 0 0 62 31 31 0 0 0 0-62Z"
      />
    </svg>
  );
}
