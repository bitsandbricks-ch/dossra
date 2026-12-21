import type { SnippetPart } from '../../format';

/** Text with the matches marked. Always plain React text: no HTML from a file reaches the page. */
export function Parts({ parts }: { parts: SnippetPart[] }) {
  return (
    <>
      {parts.map((p, i) => (p.hit ? <mark key={i}>{p.text}</mark> : <span key={i}>{p.text}</span>))}
    </>
  );
}
