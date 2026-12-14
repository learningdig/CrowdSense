const floatingLabels = [
  { className: 'float-one', icon: '⌖', title: 'Zone monitoring', sub: 'Area-by-area visibility' },
  { className: 'float-two', icon: '↗', title: 'Safer movement', sub: 'Congestion-aware routes' },
  { className: 'float-three', icon: '◉', title: 'Risk signals', sub: 'Early operational insight' },
]

export default function Hero() {
  return (
    <section className="hero" id="home">
      <div className="hero-glow glow-a" /><div className="hero-glow glow-b" />
      <div className="hero-grid" />
      {floatingLabels.map((item) => <div className={`floating-card ${item.className}`} key={item.title}><span>{item.icon}</span><div><b>{item.title}</b><small>{item.sub}</small></div></div>)}
      <div className="hero-content">
        <span className="hero-kicker"><i /> CROWD INTELLIGENCE & DECISION SUPPORT</span>
        <h1>See congestion<br /><em>before it builds.</em></h1>
        <p>Turn crowd imagery into zone-level insights, risk awareness and smarter movement decisions.</p>
        <div className="hero-actions"><a className="button button-primary" href="#analyze">Explore the dashboard <span>↗</span></a><a className="button button-ghost" href="#capabilities">Discover capabilities</a></div>
        <div className="hero-footnote"><span>01 / MONITOR</span><span>02 / ASSESS</span><span>03 / RESPOND</span></div>
      </div>
      <div className="hero-orbit orbit-one" /><div className="hero-orbit orbit-two" />
    </section>
  )
}
