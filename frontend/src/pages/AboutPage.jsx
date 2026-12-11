import { Link } from "react-router-dom";
import Navbar from "../components/Navbar";
import Footer from "../components/Footer";
import "../styles/Landing.css";
import "../styles/about.css";

const VERTICALS = [
  {
    icon: "🍽️",
    title: "Restaurants & Cafes",
    desc: "Automated WhatsApp and voice ordering, table reservations, kitchen handoffs, and live order tracking.",
  },
  {
    icon: "🛍️",
    title: "Retail Stores",
    desc: "Real-time SKU and variant stock lookup, POS sales, returns handling, and omnichannel order fulfillment.",
  },
  {
    icon: "🛒",
    title: "Grocery & Supermarkets",
    desc: "Fractional weight/unit catalog management, perishable expiry alerts, delivery slot booking, and khata tracking.",
  },
  {
    icon: "🩺",
    title: "Clinics & Polyclinics",
    desc: "Deterministic doctor slot booking, family-safe patient records, digital prescriptions, and outpatient billing.",
  },
  {
    icon: "💊",
    title: "Pharmacies",
    desc: "Medicine availability checks, prescription dispensing workflows, batch/expiry monitoring, and POS billing.",
  },
  {
    icon: "🏥",
    title: "Hospitals",
    desc: "Department-wide OPD scheduling, MRN-isolated patient charts, lab/pharmacy coordination, and daily ledger control.",
  },
];

const REGIONS = [
  {
    badge: "United States (USA — $)",
    title: "Built for US Operators",
    desc: "Includes core AI automation alongside live Google Sheets auto-sync, multi-department POS webhooks, zero-wait dispatch, and modular CRM & EMS add-ons.",
  },
  {
    badge: "United Kingdom (UK — £)",
    title: "Tailored for UK Businesses",
    desc: "Local GBP display pricing with the full expansion suite—real-time voice/WhatsApp ordering, external ERP/POS connectors, and cross-team dispatch.",
  },
  {
    badge: "Pakistan (PK — Rs.)",
    title: "Localized for Pakistan",
    desc: "Regional PKR display pricing with bilingual English & Urdu/Roman Urdu AI agents, WhatsApp commerce, and tailored operational dashboards across all 6 verticals.",
  },
];

export default function AboutPage() {
  return (
    <div className="lp about-page">
      <Navbar />

      <section className="about-hero">
        <div className="lp-container about-hero-inner">
          <div className="about-pill">About Rides AI</div>
          <h1>
            Operational AI built for{" "}
            <span className="lp-gradient-text">real-world businesses</span>
          </h1>
          <p>
            Rides AI helps customer-facing businesses answer every call and WhatsApp
            message automatically, capture accurate orders and appointments, and keep
            frontline teams synchronized without manual chaos.
          </p>
          <div className="about-hero-actions">
            <Link to="/register" className="lp-btn lp-btn-primary">
              Get Started <span>→</span>
            </Link>
            <Link to="/pricing" className="lp-btn lp-btn-secondary">
              View Plans
            </Link>
          </div>
        </div>
      </section>

      <section className="about-band">
        <div className="lp-container">
          <div className="lp-section-heading">
            <span className="lp-section-label">OUR MISSION</span>
            <h2>Turning conversations into reliable daily operations</h2>
            <p>
              We combine multilingual voice and messaging AI with vertical-specific
              operations so teams spend less time copying messages and more time serving customers.
            </p>
          </div>

          <div className="about-two-col">
            <div className="about-card">
              <h3>Why we built Rides AI</h3>
              <p>
                Restaurants, clinics, pharmacies, retail stores, and supermarkets lose
                revenue every day to missed calls, slow WhatsApp replies, double-booked
                slots, and disconnected tools. Rides AI unifies your AI receptionist
                directly with live inventory, schedules, billing, and dispatch.
              </p>
            </div>
            <div className="about-card">
              <h3>Done-for-you assisted onboarding</h3>
              <p>
                Every business operates differently. Our onboarding specialists help
                configure your catalog, doctor schedules, WhatsApp channel, and—where
                supported—Google Sheets auto-sync, custom POS/ERP webhooks, and external
                software integrations so your team launches smoothly.
              </p>
            </div>
          </div>
        </div>
      </section>

      <section className="about-band about-band-tint">
        <div className="lp-container">
          <div className="lp-section-heading">
            <span className="lp-section-label">6 INDUSTRY VERTICALS</span>
            <h2>Purpose-built workspaces for every industry</h2>
            <p>
              Each business type gets dedicated workflows, terminology, and AI guardrails
              out of the box.
            </p>
          </div>

          <div className="about-verticals-grid">
            {VERTICALS.map((v) => (
              <div className="about-vertical-card" key={v.title}>
                <div className="about-icon-badge" aria-hidden="true">
                  {v.icon}
                </div>
                <h4>{v.title}</h4>
                <p>{v.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="about-band">
        <div className="lp-container">
          <div className="lp-section-heading">
            <span className="lp-section-label">REGIONAL COVERAGE</span>
            <h2>Serving teams across UK, USA, and Pakistan</h2>
            <p>
              Fixed, transparent subscription plans tailored to your region with local
              currency display and dedicated support.
            </p>
          </div>

          <div className="about-regions-grid">
            {REGIONS.map((r) => (
              <div className="about-region-card" key={r.badge}>
                <span className="about-region-flag">{r.badge}</span>
                <h4>{r.title}</h4>
                <p>{r.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="about-band" style={{ paddingTop: 12 }}>
        <div className="lp-container">
          <div className="about-cta-box">
            <h2>Ready to automate your customer operations?</h2>
            <p>
              Launch your AI Voice &amp; WhatsApp workspace with live onboarding support
              and start handling customer requests in minutes.
            </p>
            <div className="about-hero-actions">
              <Link to="/register" className="lp-btn lp-btn-primary">
                Create Your Account <span>→</span>
              </Link>
              <Link to="/pricing" className="lp-btn lp-btn-secondary">
                Compare Regional Plans
              </Link>
            </div>
          </div>
        </div>
      </section>

      <Footer />
    </div>
  );
}
