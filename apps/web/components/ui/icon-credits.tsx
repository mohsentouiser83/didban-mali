export function IconCredits() {
  const linkStyle = 'underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-primary';
  return (
    <p dir="ltr" className="mt-3 text-center text-xs text-muted">
      <a className={linkStyle} href="https://www.figma.com/community/file/1166831539721848736" target="_blank" rel="noreferrer">
        Solar Icons by 480 Design
      </a>
      {' · '}
      <a className={linkStyle} href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">
        CC BY 4.0
      </a>
    </p>
  );
}
