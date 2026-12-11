import Link from "next/link";
import {
  Leaf, Bot, Box, PlayCircle, Columns3, LineChart, Briefcase, Target, FileText, ArrowRight,
  Sparkles, Users2, Flame, ShieldCheck,
} from "lucide-react";

const FEATURES = [
  { icon: Bot, title: "Climate helper", desc: "Describe what you want to achieve, such as cleaner air by 2045. The helper finds your goal, budget, and deadline." },
  { icon: Target, title: "Plan ideas", desc: "See climate plans ranked by cost, pollution cuts, jobs, value for money, and public support." },
  { icon: PlayCircle, title: "See the years ahead", desc: "Explore how air, pollution, water, energy, and the economy could change from 2026 to 2050." },
  { icon: Box, title: "Explore the city", desc: "See a 3D view of buildings, roads, trees, and rivers change as plans are put into action." },
  { icon: Users2, title: "Compare expert views", desc: "AI helpers look at each plan from different points of view and explain its benefits and downsides." },
  { icon: Columns3, title: "Compare plans", desc: "See how different plans may affect the environment, the economy, and people's lives." },
  { icon: Flame, title: "Explore emergencies", desc: "See how the city may cope with floods, heat, fires, and droughts." },
  { icon: Briefcase, title: "Jobs and money", desc: "See how each plan may affect jobs, the economy, costs, and how long it may take to earn back its cost." },
  { icon: FileText, title: "Create reports", desc: "Make a clear report you can read, share, or download as a PDF." },
];

const STEPS = [
  { n: "01", title: "Choose a goal", desc: "Tell the climate helper what you want to change, how much you can spend, and by when." },
  { n: "02", title: "Review plans", desc: "See a list of possible plans, ordered to help you compare them." },
  { n: "03", title: "See what may happen", desc: "Explore possible changes through 2050 and review the pros and cons." },
  { n: "04", title: "Explore the city", desc: "Watch the 3D city view change over the years." },
  { n: "05", title: "Compare and share", desc: "Compare plans and download a report to help with your decision." },
];

export default function LandingPage() {
  return (
    <div className="bg-base-950 text-ink-100 bg-grid-glow">
      {/* Nav */}
      <header className="sticky top-0 z-40 border-b border-emerald-500/10 bg-base-950/80 backdrop-blur">
        <div className="max-w-7xl mx-auto flex items-center justify-between px-6 py-4">
          <div className="flex items-center gap-2">
            <Leaf className="h-6 w-6 text-emerald-400" />
            <span className="font-display text-lg">ClimateVerse</span>
          </div>
          <nav className="hidden md:flex items-center gap-8 text-sm text-ink-300">
            <a href="#features" className="hover:text-ink-100">Features</a>
            <a href="#agents" className="hover:text-ink-100">Expert views</a>
            <a href="#twin" className="hover:text-ink-100">3D city</a>
            <a href="#how" className="hover:text-ink-100">How it works</a>
          </nav>
          <div className="flex items-center gap-3">
            <Link href="/login" className="text-sm text-ink-300 hover:text-ink-100">Log in</Link>
            <Link href="/register" className="rounded-full bg-emerald-500 text-base-950 px-4 py-2 text-sm font-medium hover:bg-emerald-400 transition-colors">
              Get started
            </Link>
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="max-w-7xl mx-auto px-6 pt-20 pb-24 grid lg:grid-cols-[1.1fr_0.9fr] gap-16 items-center">
        <div className="animate-rise">
          <span className="eyebrow">Plan for a cleaner, safer city</span>
          <h1 className="font-display text-5xl sm:text-6xl leading-[1.05] mt-4 mb-6">
            Plan for today.
            <br />
            <span className="text-emerald-400">Protect tomorrow.</span>
          </h1>
          <p className="text-lg text-ink-300 max-w-xl mb-8">
            ClimateVerse helps you plan for a cleaner, safer Pune. Choose a goal and compare
            practical climate plans for your city.
          </p>
          <div className="flex flex-wrap items-center gap-4">
            <Link href="/register" className="inline-flex items-center gap-2 rounded-full bg-emerald-500 text-base-950 px-6 py-3 font-medium hover:bg-emerald-400 transition-colors">
              Explore climate plans <ArrowRight className="h-4 w-4" />
            </Link>
            <Link href="/login" className="inline-flex items-center gap-2 rounded-full border border-emerald-500/30 px-6 py-3 text-ink-100 hover:bg-emerald-500/10 transition-colors">
              Demo login
            </Link>
          </div>
          <div className="mt-8 flex items-center gap-2 text-xs text-ink-500">
            <ShieldCheck className="h-4 w-4 text-emerald-500" />
            Demo information is ready to explore. Figures are estimates, not live readings.
          </div>
        </div>

        <div className="relative">
          <div className="glass-panel rounded-3xl p-6 animate-rise" style={{ animationDelay: "0.1s" }}>
            <div className="flex items-center justify-between mb-4">
              <span className="eyebrow">Example plan Â· Cleaner Pune by 2045</span>
              <Sparkles className="h-4 w-4 text-emerald-400 animate-pulseSlow" />
            </div>
            <div className="grid grid-cols-2 gap-3">
              {[
                { label: "CO2 by 2050", value: "10.3 Mt", change: "-28%" },
                { label: "AQI by 2050", value: "189", change: "-11%" },
                { label: "Renewable Energy", value: "48%", change: "+36pp" },
                { label: "Green Cover", value: "31%", change: "+10pp" },
                { label: "Jobs Created", value: "11,325", change: "net +7,525" },
                { label: "Sustainability rating", value: "41 / 100", change: "may improve" },
              ].map((s) => (
                <div key={s.label} className="rounded-xl bg-base-800/60 border border-emerald-500/10 p-4">
                  <p className="text-xs text-ink-500 mb-1">{s.label}</p>
                  <p className="text-2xl font-display stat-tick">{s.value}</p>
                  <p className="text-xs text-emerald-400 mt-1">{s.change}</p>
                </div>
              ))}
            </div>
          </div>
          <div className="absolute -bottom-6 -left-6 glass-panel rounded-2xl px-4 py-3 text-xs text-ink-300 hidden sm:block">
            ● EXAMPLE ESTIMATES · based on a simplified model
          </div>
        </div>
      </section>

      {/* Problem / Solution */}
      <section className="max-w-7xl mx-auto px-6 py-20 grid md:grid-cols-2 gap-12">
        <div>
          <span className="eyebrow">The problem</span>
          <h2 className="font-display text-3xl mt-3 mb-4">It is hard to know which city plans will work.</h2>
          <p className="text-ink-300">
            City planners need to weigh pollution, costs, jobs, and people's needs. It can be
            difficult to see how a plan might play out over time or compare many options.
          </p>
        </div>
        <div>
          <span className="eyebrow">The solution</span>
          <h2 className="font-display text-3xl mt-3 mb-4">See possible changes before choosing a plan.</h2>
          <p className="text-ink-300">
            ClimateVerse suggests plans for your goal, shows estimated year-by-year changes,
            explains possible benefits and downsides, and lets you explore them in a 3D city view.
          </p>
        </div>
      </section>

      {/* Features */}
      <section id="features" className="max-w-7xl mx-auto px-6 py-20">
        <span className="eyebrow">Platform</span>
        <h2 className="font-display text-3xl mt-3 mb-12">Everything a climate decision needs, in one place.</h2>
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-5">
          {FEATURES.map((f) => (
            <div key={f.title} className="glass-panel rounded-2xl p-6 hover:border-emerald-500/30 transition-colors">
              <f.icon className="h-6 w-6 text-emerald-400 mb-4" />
              <h3 className="font-display text-lg mb-2">{f.title}</h3>
              <p className="text-sm text-ink-300">{f.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* AI Agents */}
      <section id="agents" className="max-w-7xl mx-auto px-6 py-20">
        <span className="eyebrow">Different points of view</span>
        <h2 className="font-display text-3xl mt-3 mb-6">A closer look at each plan.</h2>
        <p className="text-ink-300 max-w-2xl mb-10">
          ClimateVerse's AI helpers look at a plan's effects on air, trees, travel, power,
          water, businesses, residents, jobs, and safety. Their summary highlights where views differ.
        </p>
        <div className="flex flex-wrap gap-3">
          {["Climate", "Forest", "Transport", "Energy", "Water", "Industry", "Citizen", "Economy", "Policy", "Disaster", "Coordinator"].map((a) => (
            <span key={a} className="rounded-full border border-emerald-500/25 px-4 py-2 text-sm text-ink-200">{a}</span>
          ))}
        </div>
      </section>

      {/* Digital Twin */}
      <section id="twin" className="max-w-7xl mx-auto px-6 py-20 grid lg:grid-cols-2 gap-12 items-center">
        <div>
          <span className="eyebrow">3D city view</span>
          <h2 className="font-display text-3xl mt-3 mb-4">Watch Pune transform, year by year.</h2>
          <p className="text-ink-300 mb-6">
            Explore a model of Pune with buildings, roads, trees, the Mula-Mutha river, and
            work areas. Move through the years to see how the plan could change the city.
          </p>
          <ul className="space-y-2 text-sm text-ink-300">
            <li>â†’ Select a building, green area, or river to see details</li>
            <li>â†’ Show or hide power, travel, and green-space details</li>
            <li>â†’ Play, pause, rewind, or jump to any year</li>
          </ul>
        </div>
        <div className="glass-panel rounded-3xl aspect-video flex items-center justify-center">
          <Box className="h-16 w-16 text-emerald-500/50" />
        </div>
      </section>

      {/* How it works */}
      <section id="how" className="max-w-7xl mx-auto px-6 py-20">
        <span className="eyebrow">Workflow</span>
        <h2 className="font-display text-3xl mt-3 mb-12">From goal to decision in five steps.</h2>
        <div className="grid md:grid-cols-5 gap-6">
          {STEPS.map((s) => (
            <div key={s.n}>
              <span className="font-display text-3xl text-emerald-500/50">{s.n}</span>
              <h3 className="font-display text-lg mt-2 mb-2">{s.title}</h3>
              <p className="text-sm text-ink-300">{s.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* CTA */}
      <section className="max-w-5xl mx-auto px-6 py-24 text-center">
        <h2 className="font-display text-4xl mb-4">Ready to simulate Pune's future?</h2>
        <p className="text-ink-300 mb-8">Sign in with the demo account to explore the example plans and estimates.</p>
        <Link href="/register" className="inline-flex items-center gap-2 rounded-full bg-emerald-500 text-base-950 px-8 py-3.5 font-medium hover:bg-emerald-400 transition-colors">
          Get started free <ArrowRight className="h-4 w-4" />
        </Link>
        <p className="mt-6 text-xs text-ink-500">
          These are computer-generated estimates based on a simplified model and example data.
          They show possible outcomes, not a promise or an official forecast.
        </p>
      </section>

      <footer className="border-t border-emerald-500/10 py-10">
        <div className="max-w-7xl mx-auto px-6 flex flex-col sm:flex-row items-center justify-between gap-4 text-sm text-ink-500">
          <div className="flex items-center gap-2">
            <Leaf className="h-4 w-4 text-emerald-500" /> ClimateVerse
          </div>
          <p>Plan today. Protect tomorrow.</p>
        </div>
      </footer>
    </div>
  );
}
