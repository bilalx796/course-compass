// The logo beside the app's name (docs/spec.md → Frontend structure → Restyle → Logo). The image is
// decorative: the name next to it is the text.

export function Brand({ size = 42 }: { size?: number }) {
  return (
    <div className="brand">
      <img src="/brand/app-icon.svg" alt="" width={size} height={size} />
      <span>Course Compass</span>
    </div>
  );
}
