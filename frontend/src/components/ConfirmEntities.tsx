import { useMemo, useState } from "react";
import { createContact, getAccountFull, searchAccounts, searchContacts } from "../api/client";
import type { CreateContactResult } from "../api/client";
import { rankContacts } from "../utils/nameScore";
import type {
  AccountCandidate,
  ContactCandidate,
  EntityMap,
  ExtractedParticipant,
  IdentifyEntitiesResponse,
} from "../types";

interface Props {
  result: IdentifyEntitiesResponse;
  analysisStatus: "idle" | "streaming" | "done" | "error";
  onConfirm: (entityMap: EntityMap) => void;
  onBack: () => void;
}

const SKIP_ID = "__skip__";
const CREATE_ID = "__create__";
const NO_PRIMARY_OPP = "";

export default function ConfirmEntities({
  result,
  analysisStatus,
  onConfirm,
  onBack,
}: Props) {
  const discoveredAccounts = result.account_candidates;

  const [searchedAccounts, setSearchedAccounts] = useState<AccountCandidate[]>([]);
  const [searchTerm, setSearchTerm] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searchTouched, setSearchTouched] = useState(false);

  const allAccounts = useMemo(() => {
    const seen = new Set<string>();
    const out: AccountCandidate[] = [];
    for (const a of discoveredAccounts) {
      if (!seen.has(a.id)) {
        seen.add(a.id);
        out.push(a);
      }
    }
    for (const a of searchedAccounts) {
      if (!seen.has(a.id)) {
        seen.add(a.id);
        out.push(a);
      }
    }
    return out;
  }, [discoveredAccounts, searchedAccounts]);

  const [selectedAccountId, setSelectedAccountId] = useState<string>(
    discoveredAccounts[0]?.id ?? "",
  );
  const selectedAccount: AccountCandidate | undefined = useMemo(
    () => allAccounts.find((a) => a.id === selectedAccountId),
    [allAccounts, selectedAccountId],
  );

  const [primaryOppId, setPrimaryOppId] = useState<string>(NO_PRIMARY_OPP);

  const [searchOpen, setSearchOpen] = useState<Record<string, boolean>>({});
  const [searchHits, setSearchHits] = useState<Record<string, ContactCandidate[]>>({});
  const [searchTermByName, setSearchTermByName] = useState<Record<string, string>>({});
  const [searchBusy, setSearchBusy] = useState<Record<string, boolean>>({});
  const [searchErr, setSearchErr] = useState<Record<string, string | null>>({});

  const [createdByName, setCreatedByName] = useState<Record<string, CreateContactResult>>({});
  const [creatingByName, setCreatingByName] = useState<Record<string, boolean>>({});
  const [createErrByName, setCreateErrByName] = useState<Record<string, string | null>>({});

  const [freshContactsByAcct, setFreshContactsByAcct] = useState<
    Record<string, ContactCandidate[]>
  >({});

  const accountContacts = (account: AccountCandidate): ContactCandidate[] => {
    const fresh = freshContactsByAcct[account.id] ?? [];
    return [...account.contacts, ...fresh];
  };

  const [pickByName, setPickByName] = useState<Record<string, string>>(() => {
    const initial: Record<string, string> = {};
    const seedAccount = discoveredAccounts[0];
    if (seedAccount) {
      for (const pm of result.participants) {
        const ranked = rankContacts(pm.participant, seedAccount.contacts);
        initial[pm.participant.transcript_name] = ranked[0]?.contact.id ?? SKIP_ID;
      }
    }
    return initial;
  });

  const recomputePicks = (account: AccountCandidate) => {
    setPickByName((prev) => {
      const next: Record<string, string> = {};
      for (const pm of result.participants) {
        const previous = prev[pm.participant.transcript_name];
        if (previous === SKIP_ID || previous === CREATE_ID) {
          next[pm.participant.transcript_name] = previous;
          continue;
        }
        const ranked = rankContacts(pm.participant, accountContacts(account));
        next[pm.participant.transcript_name] = ranked[0]?.contact.id ?? SKIP_ID;
      }
      return next;
    });
  };

  const handleSearchToggle = async (transcriptName: string) => {
    const isOpen = !!searchOpen[transcriptName];
    setSearchOpen((p) => ({ ...p, [transcriptName]: !isOpen }));
    if (!isOpen) {
      const term = searchTermByName[transcriptName] ?? transcriptName;
      setSearchTermByName((p) => ({ ...p, [transcriptName]: term }));
      await runGlobalSearch(transcriptName, term);
    }
  };

  const runGlobalSearch = async (transcriptName: string, term: string) => {
    if (!term.trim()) return;
    setSearchBusy((p) => ({ ...p, [transcriptName]: true }));
    setSearchErr((p) => ({ ...p, [transcriptName]: null }));
    try {
      const hits = await searchContacts(term.trim());
      setSearchHits((p) => ({ ...p, [transcriptName]: hits }));
    } catch (e) {
      setSearchErr((p) => ({
        ...p,
        [transcriptName]: e instanceof Error ? e.message : String(e),
      }));
    } finally {
      setSearchBusy((p) => ({ ...p, [transcriptName]: false }));
    }
  };

  const handleGlobalContactPick = async (
    transcriptName: string,
    contact: ContactCandidate,
  ) => {
    if (contact.account_id && contact.account_id !== selectedAccountId) {
      const existing = allAccounts.find((a) => a.id === contact.account_id);
      if (!existing) {
        const synthetic: AccountCandidate = {
          id: contact.account_id,
          name: contact.account_name ?? "(unknown account)",
          industry: null,
          contacts: [contact],
          open_opportunities: [],
        };
        setSearchedAccounts((prev) => [...prev, synthetic]);
      } else if (!accountContacts(existing).some((c) => c.id === contact.id)) {
        setFreshContactsByAcct((prev) => ({
          ...prev,
          [contact.account_id!]: [...(prev[contact.account_id!] ?? []), contact],
        }));
      }
      setSelectedAccountId(contact.account_id);
      setPrimaryOppId(NO_PRIMARY_OPP);
    } else if (selectedAccount && !accountContacts(selectedAccount).some((c) => c.id === contact.id)) {
      setFreshContactsByAcct((prev) => ({
        ...prev,
        [contact.account_id ?? selectedAccountId]: [
          ...(prev[contact.account_id ?? selectedAccountId] ?? []),
          contact,
        ],
      }));
    }
    setPickByName((prev) => ({ ...prev, [transcriptName]: contact.id }));
    setSearchOpen((prev) => ({ ...prev, [transcriptName]: false }));

    if (contact.account_id) {
      try {
        const full = await getAccountFull(contact.account_id);
        if (full) {
          setSearchedAccounts((prev) => {
            const idx = prev.findIndex((a) => a.id === full.id);
            if (idx >= 0) {
              const next = prev.slice();
              next[idx] = full;
              return next;
            }
            return [...prev, full];
          });
        }
      } catch {
        /* synthetic stays */
      }
    }
  };

  const handleCreateNow = async (participant: ExtractedParticipant) => {
    if (!selectedAccount) return;
    const tokens = participant.transcript_name.trim().split(/\s+/);
    const last = tokens.length > 1 ? tokens.pop()! : tokens[0];
    const first = tokens.join(" ") || "(unknown)";
    const firstWithPrefix = first.startsWith("TEST-") ? first : `TEST-${first}`;

    const tn = participant.transcript_name;
    setCreatingByName((p) => ({ ...p, [tn]: true }));
    setCreateErrByName((p) => ({ ...p, [tn]: null }));
    try {
      const r = await createContact({
        account_id: selectedAccount.id,
        first_name: firstWithPrefix,
        last_name: last,
        role_hint: participant.role_hint,
      });
      setCreatedByName((p) => ({ ...p, [tn]: r }));
      const newContact: ContactCandidate = {
        id: r.id,
        name: r.name,
        title: r.title,
        account_id: r.account_id,
        account_name: selectedAccount.name,
      };
      setFreshContactsByAcct((prev) => ({
        ...prev,
        [selectedAccount.id]: [...(prev[selectedAccount.id] ?? []), newContact],
      }));
      setPickByName((prev) => ({ ...prev, [tn]: r.id }));
    } catch (e) {
      setCreateErrByName((p) => ({
        ...p,
        [tn]: e instanceof Error ? e.message : String(e),
      }));
    } finally {
      setCreatingByName((p) => ({ ...p, [tn]: false }));
    }
  };

  const handleAccountChange = (id: string) => {
    setSelectedAccountId(id);
    setPrimaryOppId(NO_PRIMARY_OPP);
    const account = allAccounts.find((a) => a.id === id);
    if (account) recomputePicks(account);
  };

  const handleSearch = async () => {
    const term = searchTerm.trim();
    if (!term) return;
    setSearching(true);
    setSearchError(null);
    setSearchTouched(true);
    try {
      const candidates = await searchAccounts(term);
      setSearchedAccounts(candidates);
      if (candidates.length > 0) {
        setSelectedAccountId(candidates[0].id);
        recomputePicks(candidates[0]);
      }
    } catch (e) {
      setSearchError(e instanceof Error ? e.message : String(e));
    } finally {
      setSearching(false);
    }
  };

  const handleConfirm = () => {
    if (!selectedAccount) return;

    const pool = accountContacts(selectedAccount);
    const contacts = result.participants
      .map((pm) => {
        const pickedId = pickByName[pm.participant.transcript_name];
        if (!pickedId || pickedId === SKIP_ID || pickedId === CREATE_ID) return null;
        const c = pool.find((x) => x.id === pickedId);
        if (!c) return null;
        return {
          transcript_name: pm.participant.transcript_name,
          sf_id: c.id,
          sf_name: c.name,
          sf_title: c.title,
        };
      })
      .filter((x): x is NonNullable<typeof x> => x !== null);

    const contacts_to_create = result.participants
      .filter((pm) => pickByName[pm.participant.transcript_name] === CREATE_ID)
      .map((pm) => ({
        transcript_name: pm.participant.transcript_name,
        role_hint: pm.participant.role_hint,
      }));

    const opp = selectedAccount.open_opportunities.find((o) => o.id === primaryOppId);
    const primary_opportunity = opp ? { sf_id: opp.id, sf_name: opp.name } : null;

    onConfirm({
      account: { sf_id: selectedAccount.id, sf_name: selectedAccount.name },
      primary_opportunity,
      contacts,
      contacts_to_create,
    });
  };

  const portcoIdentified = Boolean(result.portco_guess?.trim());
  const hasAutoMatches = discoveredAccounts.length > 0;

  return (
    <div>
      <BackLink onClick={onBack} />

      <div className="mb-12">
        <h2 className="font-serif text-[44px] leading-[1.05] tracking-tightest text-bx-ink">
          Confirm who's in this call.
        </h2>
        <p className="text-[16px] text-bx-ink2 mt-3 max-w-2xl">
          Match the portfolio company and the people on the call to the
          right Salesforce records.
        </p>
      </div>

      {/* PORTFOLIO COMPANY */}
      <Section title="Portfolio company" num="A">
        {portcoIdentified ? (
          <div className="mb-4">
            <div className="font-serif text-[28px] tracking-tightest text-bx-ink">
              {result.portco_guess}
            </div>
          </div>
        ) : (
          <div className="bx-card p-5 mb-5 text-sm">
            <span className="font-medium">
              The agent didn't identify a portfolio company in this transcript.
            </span>{" "}
            <span className="text-bx-ink2">
              Normal for non-portco meetings. Search Salesforce below if one
              should be linked.
            </span>
          </div>
        )}

        {portcoIdentified && !hasAutoMatches && (
          <div className="bx-card p-5 mb-5 text-sm">
            <span className="font-medium">No matching Account in your org.</span>{" "}
            <span className="text-bx-ink2">
              Search Salesforce by name below, or pick a different transcript.
            </span>
          </div>
        )}

        {hasAutoMatches && (
          <ul className="space-y-3 mb-5">
            {discoveredAccounts.map((a, idx) => (
              <li
                key={a.id}
                className="bx-fade-in"
                style={{ animationDelay: `${idx * 80}ms` }}
              >
                <AccountCard
                  account={a}
                  selected={selectedAccountId === a.id}
                  onSelect={() => handleAccountChange(a.id)}
                  badge="Auto-matched"
                />
              </li>
            ))}
          </ul>
        )}

        <div
          className={[
            "p-5 border",
            hasAutoMatches
              ? "border-bx-line bg-bx-surface"
              : "border-bx-accent/40 bg-bx-accentSoft",
          ].join(" ")}
        >
          <div className="bx-eyebrow mb-3">
            {hasAutoMatches
              ? "Or search Salesforce for a different account"
              : "Search Salesforce for the right account"}
          </div>
          <div className="flex gap-2">
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") handleSearch();
              }}
              placeholder="Account name (e.g. Dunder Mifflin)"
              className="flex-1 border border-bx-line bg-bx-surface px-3 py-2 text-sm font-sans focus:outline-none focus:border-bx-accent placeholder:text-bx-muted"
            />
            <button
              onClick={handleSearch}
              disabled={searching || !searchTerm.trim()}
              className="bx-btn-primary"
            >
              {searching ? "Searching…" : "Search"}
            </button>
          </div>
          {searchError && (
            <div className="mt-2 text-xs text-bx-alarm">{searchError}</div>
          )}
          {searchTouched && !searching && searchedAccounts.length === 0 && !searchError && (
            <div className="mt-2 text-xs text-bx-muted">
              No Accounts in your org match "{searchTerm}". Try a shorter or
              different name.
            </div>
          )}
          {searchedAccounts.length > 0 && (
            <ul className="space-y-3 mt-5">
              {searchedAccounts.map((a, idx) => (
                <li
                  key={a.id}
                  className="bx-fade-in"
                  style={{ animationDelay: `${idx * 80}ms` }}
                >
                  <AccountCard
                    account={a}
                    selected={selectedAccountId === a.id}
                    onSelect={() => handleAccountChange(a.id)}
                    badge="Search result"
                  />
                </li>
              ))}
            </ul>
          )}
        </div>
      </Section>

      {/* PRIMARY OPPORTUNITY */}
      {selectedAccount && selectedAccount.open_opportunities.length > 0 && (
        <Section title="Primary opportunity (optional)" num="B">
          <p className="text-[14px] text-bx-ink2 mb-5 max-w-2xl">
            Is this call specifically about one of these initiatives? If yes,
            the agent defaults action items to it unless they're clearly
            about a different opportunity.
          </p>
          <ul className="space-y-2">
            <li>
              <OppRadio
                checked={primaryOppId === NO_PRIMARY_OPP}
                onChange={() => setPrimaryOppId(NO_PRIMARY_OPP)}
                label="None / call spans multiple opportunities"
                muted
              />
            </li>
            {selectedAccount.open_opportunities.map((o, idx) => (
              <li
                key={o.id}
                className="bx-fade-in"
                style={{ animationDelay: `${idx * 60}ms` }}
              >
                <OppRadio
                  checked={primaryOppId === o.id}
                  onChange={() => setPrimaryOppId(o.id)}
                  label={o.name}
                  meta={`${o.stage ?? "—"}${
                    o.amount != null ? ` · $${o.amount.toLocaleString()}` : " · no Amount"
                  }${o.close_date ? ` · close ${o.close_date}` : ""}`}
                />
              </li>
            ))}
          </ul>
        </Section>
      )}

      {/* PARTICIPANTS */}
      {result.participants.length > 0 && (
        <Section title="People mentioned in the transcript" num="C">
          {selectedAccount ? (
            <p className="text-[14px] text-bx-ink2 mb-5 max-w-2xl">
              For each person, pick the matching contact under{" "}
              <span className="font-medium text-bx-ink">{selectedAccount.name}</span>, or skip
              them if they shouldn't be linked.
            </p>
          ) : (
            <p className="text-[14px] text-bx-ink2 mb-5">
              Pick a portfolio company above to rank these people against its
              Salesforce contacts.
            </p>
          )}

          <div className="space-y-3">
            {result.participants.map((pm, idx) => {
              const tn = pm.participant.transcript_name;
              const ranked = selectedAccount
                ? rankContacts(pm.participant, accountContacts(selectedAccount))
                : [];
              const picked = pickByName[tn] ?? SKIP_ID;
              const animationDelay = `${(allAccounts.length || 1) * 80 + idx * 120}ms`;
              const isOpen = !!searchOpen[tn];
              const hits = searchHits[tn] ?? [];
              const busy = !!searchBusy[tn];
              const err = searchErr[tn];
              const created = createdByName[tn];
              const creating = !!creatingByName[tn];
              const createErr = createErrByName[tn];
              return (
                <div
                  key={tn}
                  className="bx-card p-5 bx-fade-in"
                  style={{ animationDelay }}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="font-serif text-[20px] tracking-tightest text-bx-ink leading-tight">
                        {tn}
                      </div>
                      {(pm.participant.role_hint || pm.participant.evidence) && (
                        <div className="text-[12.5px] text-bx-ink2 mt-1.5 leading-snug">
                          {pm.participant.role_hint && (
                            <span>{pm.participant.role_hint}</span>
                          )}
                          {pm.participant.role_hint && pm.participant.evidence && (
                            <span className="text-bx-muted"> · </span>
                          )}
                          {pm.participant.evidence && (
                            <span className="italic text-bx-muted">
                              "{pm.participant.evidence}"
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                    {selectedAccount && (
                      <button
                        type="button"
                        onClick={() => handleSearchToggle(tn)}
                        className="text-[10.5px] uppercase tracking-widestest font-medium text-bx-accent hover:underline whitespace-nowrap"
                      >
                        {isOpen ? "Hide search" : "Search SF →"}
                      </button>
                    )}
                  </div>

                  {selectedAccount && isOpen && (
                    <div className="mt-4 p-4 border border-bx-line bg-bx-mist">
                      <div className="flex gap-2 mb-3">
                        <input
                          type="text"
                          value={searchTermByName[tn] ?? tn}
                          onChange={(e) =>
                            setSearchTermByName((p) => ({ ...p, [tn]: e.target.value }))
                          }
                          onKeyDown={(e) => {
                            if (e.key === "Enter") runGlobalSearch(tn, searchTermByName[tn] ?? tn);
                          }}
                          className="flex-1 border border-bx-line bg-bx-surface px-3 py-1.5 text-sm focus:outline-none focus:border-bx-accent"
                        />
                        <button
                          type="button"
                          onClick={() => runGlobalSearch(tn, searchTermByName[tn] ?? tn)}
                          disabled={busy}
                          className={[
                            "px-3 py-1.5 text-[10.5px] uppercase tracking-widestest font-medium border",
                            busy
                              ? "border-bx-line text-bx-muted"
                              : "border-bx-ink bg-bx-ink text-bx-bg hover:bg-bx-accent hover:border-bx-accent",
                          ].join(" ")}
                        >
                          {busy ? "…" : "Search"}
                        </button>
                      </div>
                      {err && <div className="text-xs text-bx-alarm mb-2">{err}</div>}
                      {!busy && hits.length === 0 && !err && (
                        <div className="text-xs text-bx-muted">
                          No matches across your org. Try a shorter or different name.
                        </div>
                      )}
                      {hits.length > 0 && (
                        <ul className="space-y-1">
                          {hits.map((c) => (
                            <li key={c.id}>
                              <button
                                type="button"
                                onClick={() => handleGlobalContactPick(tn, c)}
                                className="w-full text-left px-2 py-1.5 text-sm hover:bg-bx-accentSoft transition-colors"
                              >
                                <span className="font-medium">{c.name}</span>
                                {c.title && (
                                  <span className="text-bx-muted"> · {c.title}</span>
                                )}
                                <span className="block text-[11px] text-bx-muted mt-0.5">
                                  Account: {c.account_name ?? "(unknown)"}
                                </span>
                              </button>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )}

                  {selectedAccount && (
                    <div className="mt-4 space-y-1.5">
                      {ranked.length === 0 ? (
                        <div className="text-[12.5px] text-bx-muted">
                          No close matches under this account. The agent will
                          treat them as a new contact unless you skip them, OR
                          you can search Salesforce above.
                        </div>
                      ) : (
                        ranked.map(({ contact }) => (
                          <label
                            key={contact.id}
                            className="flex items-center gap-3 py-1 cursor-pointer hover:text-bx-ink"
                          >
                            <input
                              type="radio"
                              name={`pick-${tn}`}
                              value={contact.id}
                              checked={picked === contact.id}
                              onChange={() =>
                                setPickByName((prev) => ({ ...prev, [tn]: contact.id }))
                              }
                              className="accent-bx-accent"
                            />
                            <span className="text-[14px]">
                              <span className="font-medium">{contact.name}</span>
                              {contact.title && (
                                <span className="text-bx-muted">
                                  {" · "}
                                  {contact.title}
                                </span>
                              )}
                            </span>
                          </label>
                        ))
                      )}

                      <div className="flex items-center justify-between gap-3 py-1">
                        <label className="flex items-center gap-3 cursor-pointer flex-1 min-w-0">
                          <input
                            type="radio"
                            name={`pick-${tn}`}
                            value={CREATE_ID}
                            checked={picked === CREATE_ID || Boolean(created)}
                            onChange={() =>
                              setPickByName((prev) => ({ ...prev, [tn]: CREATE_ID }))
                            }
                            className="accent-bx-accent"
                          />
                          <span className="text-[14px]">
                            <span className="font-medium text-bx-accent">
                              + Create as new contact
                            </span>
                            <span className="text-bx-muted">
                              {" "}
                              under {selectedAccount.name}
                            </span>
                          </span>
                        </label>
                        {!created ? (
                          <button
                            type="button"
                            onClick={() => handleCreateNow(pm.participant)}
                            disabled={creating || picked !== CREATE_ID}
                            className={[
                              "text-[10.5px] uppercase tracking-widestest font-medium px-3 py-1.5 border whitespace-nowrap transition-colors",
                              creating || picked !== CREATE_ID
                                ? "border-bx-line text-bx-muted cursor-not-allowed"
                                : "border-bx-accent text-bx-accent hover:bg-bx-accent hover:text-bx-bg",
                            ].join(" ")}
                          >
                            {creating ? "Creating…" : "Create now ↗"}
                          </button>
                        ) : (
                          <span className="text-[10.5px] uppercase tracking-widestest font-medium px-3 py-1.5 bg-bx-accent text-bx-bg whitespace-nowrap">
                            ✓ {created.action === "reused" ? "Already in SF" : "Created"}
                          </span>
                        )}
                      </div>
                      {createErr && (
                        <div className="text-[11px] text-bx-alarm ml-6">{createErr}</div>
                      )}
                      {created && (
                        <div className="text-[11px] font-mono ml-6 break-all">
                          <a
                            href={created.url}
                            target="_blank"
                            rel="noreferrer"
                            className="bx-link"
                          >
                            {created.url}
                          </a>
                        </div>
                      )}

                      <label className="flex items-center gap-3 py-1 cursor-pointer">
                        <input
                          type="radio"
                          name={`pick-${tn}`}
                          value={SKIP_ID}
                          checked={picked === SKIP_ID}
                          onChange={() =>
                            setPickByName((prev) => ({ ...prev, [tn]: SKIP_ID }))
                          }
                          className="accent-bx-accent"
                        />
                        <span className="text-[14px] text-bx-muted">
                          Skip — exclude this person from the extraction
                        </span>
                      </label>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </Section>
      )}

      {/* CTA bar */}
      <div className="mt-10 pt-6 border-t border-bx-line flex items-center justify-between gap-3">
        <div className="text-[12px]">
          {analysisStatus === "done" && (
            <span className="text-bx-accent font-medium inline-flex items-center gap-2">
              ● Ready to review
            </span>
          )}
          {analysisStatus === "error" && (
            <span className="text-bx-alarm">
              ✕ Something went wrong — Continue to retry
            </span>
          )}
        </div>
        <div className="flex items-center gap-3">
          <button onClick={onBack} className="bx-btn-ghost">
            Cancel
          </button>
          <button
            onClick={handleConfirm}
            disabled={!selectedAccount}
            className="bx-btn-primary"
          >
            Continue →
          </button>
        </div>
      </div>
    </div>
  );
}

// ---------- helpers ----------

function BackLink({ onClick }: { onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className="bx-eyebrow hover:text-bx-ink mb-8 inline-flex items-center gap-2 transition-colors"
    >
      ← Back
    </button>
  );
}

function Section({
  title,
  num,
  children,
}: {
  title: string;
  num: string;
  children: React.ReactNode;
}) {
  return (
    <section className="mb-12">
      <div className="flex items-baseline gap-3 mb-5">
        <span className="bx-plate text-bx-muted">{num}</span>
        <h3 className="font-serif text-[22px] tracking-tightest text-bx-ink">
          {title}
        </h3>
      </div>
      {children}
    </section>
  );
}

function OppRadio({
  checked,
  onChange,
  label,
  meta,
  muted,
}: {
  checked: boolean;
  onChange: () => void;
  label: string;
  meta?: string;
  muted?: boolean;
}) {
  return (
    <label
      className={[
        "flex items-center gap-3 border p-4 cursor-pointer bg-bx-surface transition-colors",
        checked
          ? "border-bx-accent shadow-[inset_0_0_0_1px_#1E3A2E]"
          : "border-bx-line hover:border-bx-ink/60",
      ].join(" ")}
    >
      <input
        type="radio"
        name="primary-opp"
        checked={checked}
        onChange={onChange}
        className="accent-bx-accent"
      />
      <div className="flex-1 min-w-0">
        <div
          className={[
            "text-[14px] font-medium",
            muted ? "text-bx-muted" : "text-bx-ink",
          ].join(" ")}
        >
          {label}
        </div>
        {meta && <div className="bx-stamp mt-0.5">{meta}</div>}
      </div>
    </label>
  );
}

function AccountCard({
  account,
  selected,
  onSelect,
  badge,
}: {
  account: AccountCandidate;
  selected: boolean;
  onSelect: () => void;
  badge: string;
}) {
  return (
    <label
      className={[
        "flex items-center gap-4 p-5 cursor-pointer transition-colors border",
        selected
          ? "border-bx-accent bg-bx-accentSoft shadow-[inset_0_0_0_1px_#1E3A2E]"
          : "border-bx-line bg-bx-surface hover:border-bx-ink/60",
      ].join(" ")}
    >
      <input
        type="radio"
        name="account"
        value={account.id}
        checked={selected}
        onChange={onSelect}
        className="accent-bx-accent mt-0.5"
      />
      <div className="flex-1 min-w-0">
        <div className="flex items-baseline gap-3 flex-wrap">
          <span className="font-serif text-[20px] tracking-tightest text-bx-ink truncate">
            {account.name}
          </span>
          <span className="bx-stamp uppercase">{badge}</span>
        </div>
        <div className="bx-stamp mt-1.5">
          {account.contacts.length} contact
          {account.contacts.length === 1 ? "" : "s"} ·{" "}
          {account.open_opportunities.length} open opp
          {account.open_opportunities.length === 1 ? "" : "s"}
          {account.industry ? ` · ${account.industry}` : ""} · {account.id}
        </div>
      </div>
    </label>
  );
}
