import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import AlertsBell from "../components/AlertsBell";

const alert = (kind: string, severity: string, ref: string, message: string) => ({ trip_id: 1, reference: ref, route: "Lubumbashi → Kinshasa", bus: "KAT-1", kind, severity, message, since: null, minutes: 20 });

describe("AlertsBell", () => {
  afterEach(() => vi.restoreAllMocks());

  it("compte les alertes à traiter (hors informations) et les liste au clic", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ alerts: [
      alert("late_departure", "critical", "V-001", "Départ prévu à 08:00 : 1 h 30 de retard."),
      alert("gps_silence", "warning", "V-002", "Aucun signal GPS depuis 12 min."),
      alert("departed_late", "info", "V-003", "Parti avec 20 min de retard."),
    ] }), { status: 200 }));
    render(<MemoryRouter><AlertsBell /></MemoryRouter>);
    const btn = await screen.findByRole("button", { name: /alertes d'exploitation \(2\)/i });
    await userEvent.click(btn);
    expect(await screen.findByText(/1 h 30 de retard/)).toBeInTheDocument();
    expect(screen.getByText(/Signal GPS perdu · V-002/)).toBeInTheDocument();
  });

  it("indique quand il n'y a rien à signaler", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ alerts: [] }), { status: 200 }));
    render(<MemoryRouter><AlertsBell /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: /alertes d'exploitation \(0\)/i }));
    expect(await screen.findByText(/rien à signaler/i)).toBeInTheDocument();
  });
});
