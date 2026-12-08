import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Shell } from "./components/Shell";
import { Loading } from "./components/ui";

const Dashboard = lazy(() => import("./pages/Dashboard"));
const Transactions = lazy(() => import("./pages/Transactions"));
const Network = lazy(() => import("./pages/Network"));
const Detection = lazy(() => import("./pages/Detection"));
const Explain = lazy(() => import("./pages/Explain"));
const Tracing = lazy(() => import("./pages/Tracing"));
const Accounts = lazy(() => import("./pages/Accounts"));
const AccountDetail = lazy(() => import("./pages/AccountDetail"));
const Analytics = lazy(() => import("./pages/Analytics"));

export default function App() {
  return (
    <Shell>
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/transactions" element={<Transactions />} />
          <Route path="/network" element={<Network />} />
          <Route path="/detection" element={<Detection />} />
          <Route path="/explain" element={<Explain />} />
          <Route path="/tracing" element={<Tracing />} />
          <Route path="/accounts" element={<Accounts />} />
          <Route path="/accounts/:id" element={<AccountDetail />} />
          <Route path="/analytics" element={<Analytics />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </Shell>
  );
}
