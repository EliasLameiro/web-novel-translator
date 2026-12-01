import { Link, NavLink, Outlet, Route, Routes } from "react-router";
import { PauseBanner } from "./components/PauseBanner";
import { useEvents } from "./hooks/useEvents";
import { useApplyTheme } from "./hooks/useReaderPrefs";
import AddWork from "./pages/AddWork";
import Glossary from "./pages/Glossary";
import Library from "./pages/Library";
import Queue from "./pages/Queue";
import Reader from "./pages/Reader";
import Settings from "./pages/Settings";
import WorkDetail from "./pages/WorkDetail";

function Layout() {
  return (
    <>
      <PauseBanner />
      <header className="topbar">
        <nav className="topbar-inner">
          <Link to="/" className="brand">
            <span className="brand-mark" aria-hidden>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z" />
                <path d="M4 20.5A2.5 2.5 0 0 0 6.5 23H20v-5" />
              </svg>
            </span>
            <span className="brand-name">Novelas</span>
          </Link>
          <NavLink to="/" end>
            Biblioteca
          </NavLink>
          <NavLink to="/add">Añadir</NavLink>
          <NavLink to="/queue">Cola</NavLink>
          <NavLink to="/settings">Ajustes</NavLink>
        </nav>
      </header>
      <main className="page">
        <Outlet />
      </main>
    </>
  );
}

export default function App() {
  useEvents();
  useApplyTheme();
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Library />} />
        <Route path="add" element={<AddWork />} />
        <Route path="works/:workId" element={<WorkDetail />} />
        <Route path="works/:workId/glossary" element={<Glossary />} />
        <Route path="queue" element={<Queue />} />
        <Route path="settings" element={<Settings />} />
      </Route>
      <Route path="read/:chapterId" element={<Reader />} />
    </Routes>
  );
}
