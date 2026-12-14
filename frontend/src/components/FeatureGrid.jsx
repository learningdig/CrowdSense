const features = [
  { number: '01', icon: '◎', title: 'Crowd detection', desc: 'Identify people in crowd images and turn visual scenes into measurable data.', tag: 'COMPUTER VISION' },
  { number: '02', icon: '▦', title: 'Zone-wise density', desc: 'Break a venue into zones to understand how crowd levels vary across space.', tag: 'SPATIAL ANALYSIS' },
  { number: '03', icon: '⌁', title: 'Occupancy forecasting', desc: 'Use crowd history to estimate near-term occupancy and emerging pressure.', tag: 'PREDICTIVE INSIGHT' },
  { number: '04', icon: '◉', title: 'Risk assessment', desc: 'Translate density and safety thresholds into clear operational risk levels.', tag: 'LEVEL OF SERVICE' },
  { number: '05', icon: '⇄', title: 'Congestion-aware routing', desc: 'Compare movement paths and surface alternatives around congested areas.', tag: 'SMART ROUTING' },
  { number: '06', icon: '✳', title: 'Operator recommendations', desc: 'Provide explainable actions that venue teams can review and approve.', tag: 'DECISION SUPPORT' },
]

export default function FeatureGrid() {
  return (
    <section className="section features-section" id="capabilities">
      <div className="section-heading"><div><span className="eyebrow">ONE CONNECTED WORKFLOW</span><h2>From crowd visibility to<br /><span className="text-gradient">confident decisions.</span></h2><p>Six connected capabilities designed to help operators understand what is happening and decide what to do next.</p></div><div className="section-index">CAPABILITIES <b>06</b></div></div>
      <div className="feature-grid">{features.map((feature) => <article className="feature-card" key={feature.number}><div className="feature-top"><span className="feature-icon">{feature.icon}</span><span className="feature-number">{feature.number}</span></div><h3>{feature.title}</h3><p>{feature.desc}</p><span className="feature-tag">{feature.tag}</span></article>)}</div>
    </section>
  )
}
