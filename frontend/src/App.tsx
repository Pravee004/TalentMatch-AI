import { Route, Routes } from "react-router-dom";
import Sidebar from "./components/Sidebar";
import NewChat from "./pages/NewChat";
import Jobs from "./pages/Jobs";

export default function App() {
  return (
    <div className="flex h-screen bg-paper">
      <Sidebar />
      {/* `flex flex-col` here is the fix: main must itself be a flex container
          for NewChat's `flex-1` root div to actually receive a bounded height.
          Without it, that inner div grows to full content height and
          `overflow-hidden` here just clips everything past the viewport
          instead of making it scrollable. */}
      <main className="flex h-full flex-1 flex-col overflow-hidden">
        <Routes>
          <Route path="/" element={<NewChat />} />
          <Route path="/jobs" element={<Jobs />} />
        </Routes>
      </main>
    </div>
  );
}