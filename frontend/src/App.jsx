import {
  NavLink,
  Navigate,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";

import Dashboard from "./pages/Dashboard";
import Translator from "./pages/Translator";
import Documents from "./pages/Documents";
import TranslationMemory from "./pages/TranslationMemory";
import Terminology from "./pages/Terminology";
import Review from "./pages/Review";
import Settings from "./pages/Settings";


const navItems = [
  {
    to: "/",
    label: "Dashboard",
    icon: "▦",
    end: true,
  },
  {
    to: "/translator",
    label: "Translator",
    icon: "↔",
  },
  {
    to: "/documents",
    label: "Documents",
    icon: "▤",
  },
  {
    to: "/tm",
    label: "Translation Memory",
    icon: "◫",
  },
  {
    to: "/terminology",
    label: "Terminology",
    icon: "Aa",
  },
  {
    to: "/review",
    label: "Review",
    icon: "✓",
  },
  {
    to: "/settings",
    label: "Settings",
    icon: "⚙",
  },
];


function Layout({ children }) {
  const location = useLocation();

  const activeItem = navItems.find((item) => {
    if (item.end) {
      return location.pathname === item.to;
    }

    return location.pathname.startsWith(item.to);
  });


  return (
    <div className="app-shell">

      {/* ====================================================
          SIDEBAR
      ==================================================== */}

      <aside className="sidebar">

        <div className="brand">

          <div className="brand-mark">
            T
          </div>

          <div>
            <div className="brand-title">
              TM + LLM
            </div>

            <div className="brand-subtitle">
              Hybrid Translator
            </div>
          </div>

        </div>


        <nav className="nav">

          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `nav-link ${
                  isActive ? "active" : ""
                }`
              }
            >

              <span className="nav-icon">
                {item.icon}
              </span>

              <span>
                {item.label}
              </span>

            </NavLink>
          ))}

        </nav>


        <div className="sidebar-footer">

          <span className="status-dot" />

          <span>
            Local system
          </span>

        </div>

      </aside>


      {/* ====================================================
          MAIN
      ==================================================== */}

      <main className="main-content">

        <header className="topbar">

          <div>

            <div className="eyebrow">
              WORKSPACE
            </div>

            <h1>
              {activeItem?.label ||
                "Hybrid Translator"}
            </h1>

          </div>


          <div className="topbar-status">

            <span className="status-dot" />

            API ready

          </div>

        </header>


        <section className="page-content">
          {children}
        </section>

      </main>

    </div>
  );
}


export default function App() {

  return (
    <Layout>

      <Routes>

        <Route
          path="/"
          element={<Dashboard />}
        />

        <Route
          path="/translator"
          element={<Translator />}
        />

        <Route
          path="/documents"
          element={<Documents />}
        />

        <Route
          path="/tm"
          element={<TranslationMemory />}
        />

        <Route
          path="/terminology"
          element={<Terminology />}
        />

        <Route
          path="/review"
          element={<Review />}
        />

        <Route
          path="/settings"
          element={<Settings />}
        />

        <Route
          path="*"
          element={
            <Navigate
              to="/"
              replace
            />
          }
        />

      </Routes>

    </Layout>
  );
}