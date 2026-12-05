import { useNavigate } from 'react-router-dom'
import styles from './Landing.module.css'

const FEATURES = [
  {
    icon: '◈',
    title: 'Real-Time Machine Monitoring',
    desc: 'Live state tracking across all machines and production lines. Instant visibility into RUNNING, IDLE, STOPPED and FAULT conditions.',
  },
  {
    icon: '◉',
    title: 'OEE Analytics',
    desc: 'Automatic Availability, Performance and Quality calculations. Identify bottlenecks and downtime patterns with historical trend analysis.',
  },
  {
    icon: '◇',
    title: 'Incident Management',
    desc: 'Structured incident workflow from detection to closure. Corrective actions, audit history and full lifecycle tracking.',
  },
  {
    icon: '◈',
    title: 'Quality Intelligence',
    desc: 'Inspection batch tracking with nonconformance recording. Defect classification, severity scoring and disposition workflow.',
  },
]

export default function Landing() {
  const navigate = useNavigate()

  return (
    <div className={styles.root}>
      {/* Nav bar */}
      <header className={styles.navbar}>
        <div className={styles.navBrand}>
          <span className={styles.navLogo}>FP</span>
          <span className={styles.navName}>Shop Floor</span>
        </div>
        <button className={styles.navLogin} onClick={() => navigate('/login')}>
          Sign in →
        </button>
      </header>

      {/* Hero */}
      <section className={styles.hero}>
        <div className={styles.heroInner}>
          <div className={styles.heroBadge}>Manufacturing Operations Platform</div>
          <h1 className={styles.heroTitle}>
            Operational intelligence<br />for the shop floor
          </h1>
          <p className={styles.heroSub}>
            End-to-end visibility across machines, production lines, quality, and incidents.
            Built for operators and engineers who need answers now.
          </p>
          <button className={styles.heroCta} onClick={() => navigate('/login')}>
            Enter Shop Floor
          </button>
        </div>
      </section>

      {/* Features */}
      <section className={styles.features}>
        <div className={styles.featuresInner}>
          <h2 className={styles.sectionTitle}>Platform capabilities</h2>
          <div className={styles.featureGrid}>
            {FEATURES.map(f => (
              <div key={f.title} className={styles.featureCard}>
                <span className={styles.featureIcon}>{f.icon}</span>
                <h3 className={styles.featureTitle}>{f.title}</h3>
                <p className={styles.featureDesc}>{f.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Architecture strip */}
      <section className={styles.architecture}>
        <div className={styles.archInner}>
          <div className={styles.archItem}>
            <span className={styles.archNum}>6</span>
            <span className={styles.archLabel}>Microservices</span>
          </div>
          <div className={styles.archDivider} />
          <div className={styles.archItem}>
            <span className={styles.archNum}>3</span>
            <span className={styles.archLabel}>Role tiers</span>
          </div>
          <div className={styles.archDivider} />
          <div className={styles.archItem}>
            <span className={styles.archNum}>SSE</span>
            <span className={styles.archLabel}>Live event stream</span>
          </div>
          <div className={styles.archDivider} />
          <div className={styles.archItem}>
            <span className={styles.archNum}>OEE</span>
            <span className={styles.archLabel}>ISO 22400 metrics</span>
          </div>
        </div>
      </section>

      {/* CTA footer */}
      <section className={styles.ctaSection}>
        <h2 className={styles.ctaTitle}>Ready to get started?</h2>
        <p className={styles.ctaSub}>Sign in with your account to access the platform.</p>
        <button className={styles.ctaBtn} onClick={() => navigate('/login')}>
          Go to login
        </button>
      </section>

      <footer className={styles.footer}>
        <span>Shop Floor · NovaTech Industries</span>
      </footer>
    </div>
  )
}
