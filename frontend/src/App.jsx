import { CheckCircle2, XCircle, Info } from "lucide-react";
import { useHashRoute, useToasts } from "./lib.jsx";
import Sidebar from "./components/Sidebar.jsx";
import NewReview from "./pages/NewReview.jsx";
import History from "./pages/History.jsx";
import ReviewDetail from "./pages/ReviewDetail.jsx";
import Repos from "./pages/Repos.jsx";

function Toaster() {
  const items = useToasts();
  const icon = { good: CheckCircle2, bad: XCircle, info: Info };
  return (
    <div className="toaster" aria-live="polite">
      {items.map((t) => {
        const Icon = icon[t.kind] || Info;
        return (
          <div key={t.id} className={`toast tone-${t.kind}`}>
            <Icon size={16} /> {t.message}
          </div>
        );
      })}
    </div>
  );
}

export default function App() {
  const path = useHashRoute();
  const reviewMatch = path.match(/^\/review\/([\w-]+)/);

  let page;
  if (reviewMatch) page = <ReviewDetail id={reviewMatch[1]} key={reviewMatch[1]} />;
  else if (path.startsWith("/history")) page = <History />;
  else if (path.startsWith("/repos")) page = <Repos />;
  else page = <NewReview />;

  return (
    <div className="app">
      <Sidebar path={path} />
      <main className="main">
        <div className="page">{page}</div>
      </main>
      <Toaster />
    </div>
  );
}
