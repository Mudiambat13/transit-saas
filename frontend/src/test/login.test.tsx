import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider } from "../services/auth";
import LoginPage from "../features/auth/LoginPage";

describe("LoginPage", () => {
  afterEach(() => { vi.restoreAllMocks(); localStorage.clear(); });

  it("affiche l'erreur renvoyée par l'API en cas d'identifiants incorrects", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: "Email ou mot de passe incorrect.", code: "invalid_credentials" }), { status: 401 }));
    render(<MemoryRouter><AuthProvider><LoginPage /></AuthProvider></MemoryRouter>);
    await userEvent.type(screen.getByLabelText(/e-mail/i), "a@b.cd");
    await userEvent.type(screen.getByLabelText(/mot de passe/i), "mauvais");
    await userEvent.click(screen.getByRole("button", { name: /se connecter/i }));
    expect(await screen.findByText("Email ou mot de passe incorrect.")).toBeInTheDocument();
  });

  it("demande le code de la double authentification avant d'ouvrir la session", async () => {
    const me = { id: 1, email: "a@b.cd", full_name: "A", is_platform_admin: false, role: "COMPANY_ADMIN", agency_id: null, permissions: [], tenant: null };
    const spy = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ mfa_required: true, mfa_token: "jeton-mfa" }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ access: "A", refresh: "R", user: me }), { status: 200 }));
    render(<MemoryRouter><AuthProvider><LoginPage /></AuthProvider></MemoryRouter>);
    await userEvent.type(screen.getByLabelText(/e-mail/i), "a@b.cd");
    await userEvent.type(screen.getByLabelText(/mot de passe/i), "secret");
    await userEvent.click(screen.getByRole("button", { name: /se connecter/i }));
    const field = await screen.findByLabelText(/code de vérification/i);
    expect(localStorage.length).toBe(0);  // aucune session avant le second facteur
    await userEvent.type(field, "123456");
    await userEvent.click(screen.getByRole("button", { name: /valider/i }));
    await vi.waitFor(() => expect(spy).toHaveBeenCalledTimes(2));
    const [url, init] = spy.mock.calls[1] as [string, RequestInit];
    expect(url).toContain("/auth/login/mfa/");
    expect(JSON.parse(String(init.body))).toEqual({ mfa_token: "jeton-mfa", code: "123456" });
  });
});
