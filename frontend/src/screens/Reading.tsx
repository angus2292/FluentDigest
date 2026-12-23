import type { Session } from '../api/client'
import { Stages } from '../Stages'

export function ArticleView({ article, heading }: { article: Session['article']; heading: 'h1' | 'h2' }) {
  const Heading = heading
  const topic = article.category[0].toUpperCase() + article.category.slice(1)
  return (
    <article className="passage">
      <Heading>{article.title}</Heading>
      <p className="byline">
        {topic}, {article.level} level
        {article.source_url && (
          <>
            . Based on reporting at{' '}
            <a href={article.source_url} target="_blank" rel="noreferrer">
              {new URL(article.source_url).hostname.replace(/^www\./, '')}
            </a>
          </>
        )}
      </p>
      {article.body.split(/\n\s*\n/).map((paragraph, i) => (
        <p key={i}>{paragraph}</p>
      ))}
    </article>
  )
}

export function Reading({
  session,
  returning,
  onReady,
}: {
  session: Session
  returning: boolean
  onReady: () => void
}) {
  return (
    <section className="sheet">
      <Stages current="Read" />
      <div className="sheet-body">
        <ArticleView article={session.article} heading="h1" />
      </div>
      <div className="sheet-foot">
        <button className="primary" onClick={onReady}>
          {returning ? 'Back to answering' : "I'm ready to answer"}
        </button>
        <p className="muted">
          {returning
            ? 'Your recordings are kept. The article is hidden again once you continue.'
            : 'The article is hidden once you continue. Read it until you can retell it.'}
        </p>
      </div>
    </section>
  )
}
