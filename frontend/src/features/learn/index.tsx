import { Card, Grid, Icon, Page, type IconName } from '../../ui'

const PARTS: { to: string; icon: IconName; title: string; text: string }[] = [
  { to: '/learn/basics', icon: 'bulb', title: 'Fundamentals', text: 'Short lessons on what wins and loses games: safe pieces, good habits, the basic tactics.' },
  { to: '/learn/courses', icon: 'book', title: 'Opening courses', text: 'The lines you\'ll really meet, a few moves deep, with the plan in plain words.' },
  { to: '/learn/mates', icon: 'crown', title: 'Checkmates', text: 'The patterns that finish games, then finding them in real positions.' },
  { to: '/learn/endgames', icon: 'king', title: 'Endgames', text: 'The endings every player needs, played out against the engine until you can do them cold.' },
  { to: '/learn/vision', icon: 'eye', title: 'Board vision', text: 'Quick drills for seeing the board: squares, knight moves, undefended pieces.' },
  { to: '/learn/explorer', icon: 'compass', title: 'Opening explorer', text: 'All 3,865 named openings, to look through and practise.' },
]

export default function LearnPage() {
  return (
    <Page title="Learn" intro="Work through these a little at a time. Home picks the next one for you.">
      <Grid min={300}>
        {PARTS.map((p) => (
          <Card key={p.to} to={p.to} className="learn-card">
            <Icon name={p.icon} size={30} />
            <h2>{p.title}</h2>
            <p>{p.text}</p>
          </Card>
        ))}
      </Grid>
    </Page>
  )
}
