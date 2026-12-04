/** Six-step project wizard with save-as-draft and resume (blueprint 9.1). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode, type SyntheticEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";

import { identityApi } from "../api/identity";
import {
  DELIVERABLE_LABELS,
  FORMAT_LABELS,
  GRID_LABELS,
  PHASE_LABELS,
  PRIORITY_LABELS,
  REVIEW_LABELS,
  TYPE_LABELS,
  options,
} from "../api/labels";
import {
  clientsApi,
  projectsApi,
  type CountryCode,
  type DeliverableFormat,
  type DeliverableInput,
  type DeliverableType,
  type Determination,
  type EquipmentEntry,
  type GridConnection,
  type IndiaAuthority,
  type Priority,
  type Project,
  type ProjectType,
  type ProjectUpdateInput,
  type ReviewLevel,
  type ServicePhase,
  type USAuthority,
} from "../api/projects";
import { useAuth } from "../auth/authState";
import {
  Alert,
  Button,
  Card,
  CheckboxField,
  SelectField,
  TextAreaField,
  TextField,
} from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { IntakeChecklist, JurisdictionBanner, ProjectFiles } from "./projectParts";

const STEPS = [
  "Basic data",
  "Location and authority",
  "Electrical system",
  "Equipment",
  "Scope and deliverables",
  "Uploads and completeness",
];

const COUNTRY_DEFAULTS: Record<
  CountryCode,
  { currency: string; unit_system: "metric" | "imperial"; timezone: string }
> = {
  IN: { currency: "INR", unit_system: "metric", timezone: "Asia/Kolkata" },
  US: { currency: "USD", unit_system: "imperial", timezone: "America/Chicago" },
};

const DETERMINATION_OPTIONS = [
  { value: "not_determined", label: "Not determined yet" },
  { value: "required", label: "Required" },
  { value: "not_required", label: "Not required" },
];

/** Empty text becomes null so optional values can be cleared. */
const orNull = (value: string): string | null => (value.trim() === "" ? null : value.trim());

function Stepper({ current, projectId }: { current: number; projectId?: string }) {
  return (
    <nav aria-label="Wizard steps">
      <ol className="flex flex-wrap gap-2 text-sm">
        {STEPS.map((label, index) => {
          const step = index + 1;
          const active = step === current;
          const content = (
            <span
              className={`inline-flex items-center gap-1 rounded-full px-3 py-1 ${
                active ? "bg-slate-900 text-white" : "bg-white text-slate-700 ring-1 ring-slate-200"
              }`}
            >
              {step}. {label}
            </span>
          );
          return (
            <li key={label} aria-current={active ? "step" : undefined}>
              {projectId && !active ? (
                <Link to={`/projects/${projectId}/edit?step=${String(step)}`}>{content}</Link>
              ) : (
                content
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

function StepActions({
  busy,
  step,
  onSaveDraft,
}: {
  busy: boolean;
  step: number;
  onSaveDraft: () => void;
}) {
  return (
    <div className="flex flex-wrap gap-2 border-t border-slate-100 pt-4">
      <Button type="submit" busy={busy}>
        {step < STEPS.length ? "Save and continue" : "Finish"}
      </Button>
      <Button variant="secondary" disabled={busy} onClick={onSaveDraft}>
        Save draft and exit
      </Button>
    </div>
  );
}

function Grid({ children }: { children: ReactNode }) {
  return <div className="grid gap-4 sm:grid-cols-2">{children}</div>;
}

// ---- Step 1 -----------------------------------------------------------------------------

function useTeamAndClients(orgId: string) {
  const { can } = useAuth();
  const clients = useQuery({
    queryKey: ["clients", orgId, "", false],
    queryFn: () => clientsApi.list(orgId),
    enabled: can("clients.read"),
  });
  const members = useQuery({
    queryKey: ["members", orgId],
    queryFn: () => identityApi.members(orgId),
    enabled: can("members.read"),
  });
  return { clients, members };
}

function BasicStep({
  project,
  onSubmit,
  busy,
  onSaveDraft,
}: {
  project: Project | null;
  onSubmit: (body: Record<string, unknown>, exit: boolean) => void;
  busy: boolean;
  onSaveDraft?: () => void;
}) {
  const { membership } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const orgCountry: CountryCode =
    membership?.organization.registration_country === "US" ? "US" : "IN";
  const { clients, members } = useTeamAndClients(orgId);
  const [country, setCountry] = useState<CountryCode>(project?.country_code ?? orgCountry);
  const defaults = COUNTRY_DEFAULTS[country];
  const [name, setName] = useState(project?.name ?? "");
  const [number, setNumber] = useState(project?.project_number ?? "");
  const [clientId, setClientId] = useState(project?.client?.id ?? "");
  const [type, setType] = useState<ProjectType>(project?.project_type ?? "rooftop_pv");
  const [currency, setCurrency] = useState(project?.currency ?? defaults.currency);
  const [units, setUnits] = useState<"metric" | "imperial">(
    project?.unit_system ?? defaults.unit_system,
  );
  const [timezone, setTimezone] = useState(project?.timezone ?? defaults.timezone);
  const [scheme, setScheme] = useState(project?.pm_surya_ghar_scheme ?? false);
  const [priority, setPriority] = useState<Priority>(project?.priority ?? "normal");
  const [pmId, setPmId] = useState(project?.project_manager?.id ?? "");
  const [due, setDue] = useState(project?.due_date ?? "");

  const changeCountry = (value: CountryCode) => {
    setCountry(value);
    // Suggest the country's defaults; the user confirms or edits them (blueprint 9.1 step 1).
    setCurrency(COUNTRY_DEFAULTS[value].currency);
    setUnits(COUNTRY_DEFAULTS[value].unit_system);
    setTimezone(COUNTRY_DEFAULTS[value].timezone);
    if (value !== "IN") setScheme(false);
  };

  const body = (): Record<string, unknown> => ({
    name,
    ...(project ? {} : { country_code: country }),
    project_number: orNull(number),
    client_id: clientId || null,
    project_type: type,
    currency: currency.trim().toUpperCase(),
    unit_system: units,
    timezone: timezone.trim(),
    pm_surya_ghar_scheme: scheme,
    priority,
    project_manager_id: pmId || null,
    due_date: due || null,
  });
  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    onSubmit(body(), false);
  };
  const pmOptions = (members.data ?? [])
    .filter(
      (m) =>
        m.status === "active" && !m.role.startsWith("client_") && m.role !== "external_reviewer",
    )
    .map((m) => ({ value: m.user_id, label: `${m.full_name} (${m.role_label})` }));

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <Grid>
        <TextField
          label="Project name"
          required
          value={name}
          onChange={(e) => {
            setName(e.target.value);
          }}
        />
        <TextField
          label="Project number"
          hint={project ? undefined : "Leave blank to number it automatically (PRJ-0001 …)."}
          value={number}
          onChange={(e) => {
            setNumber(e.target.value);
          }}
        />
        <SelectField
          label="Client"
          value={clientId}
          onChange={setClientId}
          options={[
            { value: "", label: clients.isPending ? "Loading clients…" : "No client selected yet" },
            ...(clients.data ?? []).map((c) => ({ value: c.id, label: c.company_name })),
          ]}
        />
        <SelectField
          label="Project type"
          value={type}
          onChange={(v) => {
            setType(v as ProjectType);
          }}
          options={options(TYPE_LABELS)}
        />
        {project ? (
          <div>
            <p className="block text-sm font-medium text-slate-700">Country pack</p>
            <p className="mt-2 text-sm">
              {project.country_code === "IN" ? "India" : "United States"} (fixed once the project is
              created)
            </p>
          </div>
        ) : (
          <SelectField
            label="Country pack"
            value={country}
            onChange={(v) => {
              changeCountry(v as CountryCode);
            }}
            options={[
              { value: "IN", label: "India" },
              { value: "US", label: "United States" },
            ]}
          />
        )}
        <TextField
          label="Currency"
          hint="Suggested from the country. Confirm or change."
          maxLength={3}
          value={currency}
          onChange={(e) => {
            setCurrency(e.target.value);
          }}
        />
        <SelectField
          label="Unit system"
          value={units}
          onChange={(v) => {
            setUnits(v as "metric" | "imperial");
          }}
          options={[
            { value: "metric", label: "Metric" },
            { value: "imperial", label: "Imperial (US customary)" },
          ]}
        />
        <TextField
          label="Time zone"
          hint="IANA name, for example Asia/Kolkata or America/Chicago."
          value={timezone}
          onChange={(e) => {
            setTimezone(e.target.value);
          }}
        />
        <SelectField
          label="Priority"
          value={priority}
          onChange={(v) => {
            setPriority(v as Priority);
          }}
          options={options(PRIORITY_LABELS)}
        />
        <SelectField
          label="Project manager"
          value={pmId}
          onChange={setPmId}
          options={[{ value: "", label: "Not assigned" }, ...pmOptions]}
        />
        <TextField
          label="Due date"
          type="date"
          value={due}
          onChange={(e) => {
            setDue(e.target.value);
          }}
        />
      </Grid>
      {(project?.country_code ?? country) === "IN" ? (
        <CheckboxField
          label="PM Surya Ghar residential scheme project"
          hint="Tick only if this project is actually in the scheme. Scheme rules are never applied to other projects."
          checked={scheme}
          onChange={setScheme}
        />
      ) : null}
      {project && onSaveDraft ? (
        <StepActions
          busy={busy}
          step={1}
          onSaveDraft={() => {
            onSubmit(body(), true);
          }}
        />
      ) : (
        <div className="flex gap-2 border-t border-slate-100 pt-4">
          <Button type="submit" busy={busy} disabled={!name.trim()}>
            Create draft and continue
          </Button>
          <Link to="/projects" className="inline-flex items-center px-3 text-sm underline">
            Cancel
          </Link>
        </div>
      )}
    </form>
  );
}

// ---- Step 2 -----------------------------------------------------------------------------

function LocationStep({
  project,
  save,
  busy,
  onProject,
}: {
  project: Project;
  save: (patch: ProjectUpdateInput, extra: (() => Promise<Project>) | null, exit: boolean) => void;
  busy: boolean;
  onProject: (p: Project) => void;
}) {
  const { membership } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const india = project.country_code === "IN";
  const [f, setF] = useState({
    address: project.address ?? "",
    city_county: project.city_county ?? "",
    district: project.district ?? "",
    state_region: project.state_region ?? "",
    postal_code: project.postal_code ?? "",
    latitude: project.latitude ?? "",
    longitude: project.longitude ?? "",
    utility_or_discom: project.utility_or_discom ?? "",
    ahj_name: project.ahj_name ?? "",
  });
  const [inA, setInA] = useState<IndiaAuthority>(project.authority.india ?? {});
  const [usA, setUsA] = useState<USAuthority>(project.authority.us ?? {});
  const set = (key: keyof typeof f) => (e: { target: { value: string } }) => {
    setF({ ...f, [key]: e.target.value });
  };
  const run = (exit: boolean) => {
    const patch: ProjectUpdateInput = {
      address: orNull(f.address),
      city_county: orNull(f.city_county),
      district: india ? orNull(f.district) : null,
      state_region: orNull(f.state_region),
      postal_code: orNull(f.postal_code),
      latitude: orNull(f.latitude),
      longitude: orNull(f.longitude),
      utility_or_discom: orNull(f.utility_or_discom),
      ahj_name: orNull(f.ahj_name),
    };
    const authority = india
      ? clean(inA as Record<string, unknown>)
      : clean(usA as Record<string, unknown>);
    save(
      patch,
      () =>
        projectsApi.updateAuthority(
          orgId,
          project.id,
          india ? { india: authority } : { us: authority },
        ),
      exit,
    );
  };

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        run(false);
      }}
      className="space-y-6"
      noValidate
    >
      <JurisdictionBanner project={project} onChanged={onProject} />
      <fieldset className="space-y-4">
        <legend className="text-base font-semibold">Site location</legend>
        <TextAreaField label="Street address" value={f.address} onChange={set("address")} />
        <Grid>
          <TextField
            label={india ? "City" : "City / municipality"}
            value={f.city_county}
            onChange={set("city_county")}
          />
          {india ? (
            <TextField label="District" value={f.district} onChange={set("district")} />
          ) : null}
          <TextField label="State" value={f.state_region} onChange={set("state_region")} />
          <TextField
            label={india ? "PIN code" : "ZIP code"}
            value={f.postal_code}
            onChange={set("postal_code")}
          />
          <TextField
            label="Latitude"
            inputMode="decimal"
            hint="Decimal degrees, e.g. 28.6139"
            value={f.latitude}
            onChange={set("latitude")}
          />
          <TextField
            label="Longitude"
            inputMode="decimal"
            hint="Decimal degrees, e.g. 77.2090"
            value={f.longitude}
            onChange={set("longitude")}
          />
        </Grid>
      </fieldset>
      {india ? (
        <fieldset className="space-y-4">
          <legend className="text-base font-semibold">India: DISCOM and approvals</legend>
          <Grid>
            <TextField
              label="DISCOM / distribution licensee"
              value={f.utility_or_discom}
              onChange={set("utility_or_discom")}
            />
            <TextField
              label="SERC / state commission"
              value={inA.serc ?? ""}
              onChange={(e) => {
                setInA({ ...inA, serc: e.target.value });
              }}
            />
            <TextField
              label="Consumer category"
              hint="As shown on the electricity bill."
              value={inA.consumer_category ?? ""}
              onChange={(e) => {
                setInA({ ...inA, consumer_category: e.target.value });
              }}
            />
            <div className="grid grid-cols-2 gap-2">
              <TextField
                label="Sanctioned / contract demand"
                inputMode="decimal"
                value={inA.sanctioned_demand_value ?? ""}
                onChange={(e) => {
                  setInA({ ...inA, sanctioned_demand_value: e.target.value });
                }}
              />
              <SelectField
                label="Unit"
                value={inA.sanctioned_demand_unit ?? ""}
                onChange={(v) => {
                  setInA({
                    ...inA,
                    sanctioned_demand_unit: (v || null) as IndiaAuthority["sanctioned_demand_unit"],
                  });
                }}
                options={[
                  { value: "", label: "—" },
                  { value: "kW", label: "kW" },
                  { value: "kVA", label: "kVA" },
                ]}
              />
            </div>
            <SelectField
              label="Metering arrangement"
              value={inA.metering_arrangement ?? "not_determined"}
              onChange={(v) => {
                setInA({
                  ...inA,
                  metering_arrangement: v as IndiaAuthority["metering_arrangement"],
                });
              }}
              options={[
                { value: "not_determined", label: "Not determined yet" },
                { value: "net_metering", label: "Net metering" },
                { value: "net_billing", label: "Net billing" },
                { value: "gross_metering", label: "Gross metering" },
                { value: "other", label: "Other" },
              ]}
            />
            <SelectField
              label="Electrical inspector / CEIG approval"
              value={inA.electrical_inspector_status ?? "not_determined"}
              onChange={(v) => {
                setInA({ ...inA, electrical_inspector_status: v as Determination });
              }}
              options={DETERMINATION_OPTIONS}
            />
            <TextField
              label="Source for the inspector decision"
              hint="Where this was confirmed (document, officer, web page)."
              value={inA.electrical_inspector_source ?? ""}
              onChange={(e) => {
                setInA({ ...inA, electrical_inspector_source: e.target.value });
              }}
            />
          </Grid>
          <p className="text-xs text-slate-500">
            The metering arrangement and inspector applicability are recorded as the team enters
            them. The software never infers them from the state.
          </p>
        </fieldset>
      ) : (
        <fieldset className="space-y-4">
          <legend className="text-base font-semibold">United States: AHJ, utility and codes</legend>
          <Grid>
            <TextField
              label="AHJ / building department"
              value={f.ahj_name}
              onChange={set("ahj_name")}
            />
            <TextField
              label="Utility / interconnection provider"
              value={f.utility_or_discom}
              onChange={set("utility_or_discom")}
            />
            <TextField
              label="County"
              value={usA.county ?? ""}
              onChange={(e) => {
                setUsA({ ...usA, county: e.target.value });
              }}
            />
            <TextField
              label="City / municipality (jurisdiction)"
              value={usA.city_municipality ?? ""}
              onChange={(e) => {
                setUsA({ ...usA, city_municipality: e.target.value });
              }}
            />
            <TextField
              label="NEC edition adopted by this AHJ"
              hint="Enter only what the AHJ has adopted. Never assume the latest edition."
              value={usA.adopted_nec_edition ?? ""}
              onChange={(e) => {
                setUsA({ ...usA, adopted_nec_edition: e.target.value });
              }}
            />
            <TextField
              label="Where the adopted edition was confirmed"
              value={usA.adopted_code_source ?? ""}
              onChange={(e) => {
                setUsA({ ...usA, adopted_code_source: e.target.value });
              }}
            />
            <SelectField
              label="PE stamp"
              value={usA.pe_stamp_status ?? "not_determined"}
              onChange={(v) => {
                setUsA({ ...usA, pe_stamp_status: v as Determination });
              }}
              options={DETERMINATION_OPTIONS}
            />
            <TextField
              label="PE stamp evidence"
              hint="Link or document reference."
              value={usA.pe_stamp_evidence ?? ""}
              onChange={(e) => {
                setUsA({ ...usA, pe_stamp_evidence: e.target.value });
              }}
            />
            <TextField
              label="Utility interconnection rules / application version"
              value={usA.interconnection_rules_reference ?? ""}
              onChange={(e) => {
                setUsA({ ...usA, interconnection_rules_reference: e.target.value });
              }}
            />
          </Grid>
          <TextAreaField
            label="Local amendments"
            value={usA.local_amendments ?? ""}
            onChange={(e) => {
              setUsA({ ...usA, local_amendments: e.target.value });
            }}
          />
          <TextAreaField
            label="Building / fire code notes"
            value={usA.building_fire_code_notes ?? ""}
            onChange={(e) => {
              setUsA({ ...usA, building_fire_code_notes: e.target.value });
            }}
          />
        </fieldset>
      )}
      <StepActions
        busy={busy}
        step={2}
        onSaveDraft={() => {
          run(true);
        }}
      />
    </form>
  );
}

/** Drop empty strings so optional authority fields are stored as null. */
function clean(values: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(
    Object.entries(values).map(([k, v]) => [k, typeof v === "string" ? orNull(v) : v]),
  );
}

// ---- Step 3 -----------------------------------------------------------------------------

function ElectricalStep({
  project,
  save,
  busy,
}: {
  project: Project;
  save: (patch: ProjectUpdateInput, extra: null, exit: boolean) => void;
  busy: boolean;
}) {
  const [grid, setGrid] = useState<GridConnection>(project.grid_connection);
  const [phase, setPhase] = useState<ServicePhase>(project.service_phase);
  const [voltage, setVoltage] = useState(project.service_voltage_v ?? "");
  const [frequency, setFrequency] = useState(project.frequency_hz ?? "");
  const [dc, setDc] = useState(project.target_dc_capacity_kw ?? "");
  const [ac, setAc] = useState(project.target_ac_capacity_kw ?? "");
  const [notes, setNotes] = useState(project.existing_service_notes ?? "");
  const patch = (): ProjectUpdateInput => ({
    grid_connection: grid,
    service_phase: phase,
    service_voltage_v: orNull(voltage),
    frequency_hz: orNull(frequency),
    target_dc_capacity_kw: orNull(dc),
    target_ac_capacity_kw: orNull(ac),
    existing_service_notes: orNull(notes),
  });
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        save(patch(), null, false);
      }}
      className="space-y-4"
      noValidate
    >
      <Alert tone="info">
        Enter values as confirmed from utility or site records. Leave a field blank if it is not
        known yet: the software never guesses electrical values.
      </Alert>
      <Grid>
        <SelectField
          label="Grid connection"
          value={grid}
          onChange={(v) => {
            setGrid(v as GridConnection);
          }}
          options={options(GRID_LABELS)}
        />
        <SelectField
          label="Service phase"
          value={phase}
          onChange={(v) => {
            setPhase(v as ServicePhase);
          }}
          options={options(PHASE_LABELS)}
        />
        <TextField
          label="Service voltage (V)"
          inputMode="decimal"
          value={voltage}
          onChange={(e) => {
            setVoltage(e.target.value);
          }}
        />
        <TextField
          label="Grid frequency (Hz)"
          inputMode="decimal"
          value={frequency}
          onChange={(e) => {
            setFrequency(e.target.value);
          }}
        />
        <TextField
          label="Target DC capacity (kW)"
          inputMode="decimal"
          hint="The client's target PV array size."
          value={dc}
          onChange={(e) => {
            setDc(e.target.value);
          }}
        />
        <TextField
          label="Target AC capacity (kW)"
          inputMode="decimal"
          value={ac}
          onChange={(e) => {
            setAc(e.target.value);
          }}
        />
      </Grid>
      <TextAreaField
        label="Existing service / main switchboard information"
        value={notes}
        onChange={(e) => {
          setNotes(e.target.value);
        }}
      />
      <StepActions
        busy={busy}
        step={3}
        onSaveDraft={() => {
          save(patch(), null, true);
        }}
      />
    </form>
  );
}

// ---- Step 4 -----------------------------------------------------------------------------

function EquipmentFields({
  title,
  value,
  onChange,
}: {
  title: string;
  value: EquipmentEntry;
  onChange: (v: EquipmentEntry) => void;
}) {
  return (
    <fieldset className="space-y-3 rounded-lg border border-slate-200 p-4">
      <legend className="px-1 text-sm font-semibold">{title}</legend>
      <Grid>
        <TextField
          label={`${title} manufacturer`}
          value={value.manufacturer ?? ""}
          onChange={(e) => {
            onChange({ ...value, manufacturer: e.target.value });
          }}
        />
        <TextField
          label={`${title} model`}
          value={value.model ?? ""}
          onChange={(e) => {
            onChange({ ...value, model: e.target.value });
          }}
        />
        <SelectField
          label={`${title} data source`}
          value={value.source ?? "manual_entry"}
          onChange={(v) => {
            onChange({ ...value, source: v as EquipmentEntry["source"] });
          }}
          options={[
            { value: "manual_entry", label: "Manual entry" },
            { value: "customer_supplied", label: "Customer-supplied" },
            { value: "catalogue", label: "Catalogue" },
          ]}
        />
        <TextField
          label={`${title} notes`}
          value={value.notes ?? ""}
          onChange={(e) => {
            onChange({ ...value, notes: e.target.value });
          }}
        />
      </Grid>
    </fieldset>
  );
}

function EquipmentStep({
  project,
  save,
  busy,
}: {
  project: Project;
  save: (patch: ProjectUpdateInput, extra: null, exit: boolean) => void;
  busy: boolean;
}) {
  const storage = project.project_type === "pv_bess" || project.project_type === "bess_only";
  const pv = project.project_type !== "bess_only";
  const [module, setModule] = useState<EquipmentEntry>(project.equipment_intake.module ?? {});
  const [inverter, setInverter] = useState<EquipmentEntry>(project.equipment_intake.inverter ?? {});
  const [battery, setBattery] = useState<EquipmentEntry>(project.equipment_intake.battery ?? {});
  const entry = (e: EquipmentEntry) => {
    const cleaned = clean(e as Record<string, unknown>) as EquipmentEntry;
    return cleaned.manufacturer || cleaned.model || cleaned.notes ? cleaned : null;
  };
  const patch = (): ProjectUpdateInput => ({
    equipment_intake: {
      module: pv ? entry(module) : null,
      inverter: entry(inverter),
      battery: storage ? entry(battery) : null,
    },
  });
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        save(patch(), null, false);
      }}
      className="space-y-4"
      noValidate
    >
      <Alert tone="info">
        Record the equipment the client has in mind. These are unverified notes: the verified
        equipment catalogue and datasheet checks arrive in a later release. Upload datasheets in
        step 6.
      </Alert>
      {pv ? <EquipmentFields title="PV module" value={module} onChange={setModule} /> : null}
      <EquipmentFields
        title={storage && !pv ? "Power conversion system" : "Inverter"}
        value={inverter}
        onChange={setInverter}
      />
      {storage ? <EquipmentFields title="Battery" value={battery} onChange={setBattery} /> : null}
      <StepActions
        busy={busy}
        step={4}
        onSaveDraft={() => {
          save(patch(), null, true);
        }}
      />
    </form>
  );
}

// ---- Step 5 -----------------------------------------------------------------------------

interface DeliverableRow {
  selected: boolean;
  format: DeliverableFormat;
  review_level: ReviewLevel;
  due_date: string;
  description: string;
}

function DeliverablesStep({
  project,
  saveDeliverables,
  busy,
}: {
  project: Project;
  saveDeliverables: (items: DeliverableInput[], exit: boolean) => void;
  busy: boolean;
}) {
  const types = Object.keys(DELIVERABLE_LABELS) as DeliverableType[];
  const [rows, setRows] = useState<Record<DeliverableType, DeliverableRow>>(() => {
    const initial = {} as Record<DeliverableType, DeliverableRow>;
    for (const t of types) {
      const existing = project.deliverables.find((d) => d.deliverable_type === t);
      initial[t] = {
        selected: Boolean(existing),
        format: existing?.format ?? (t === "cable_schedule" || t === "boq" ? "xlsx" : "pdf"),
        review_level: existing?.review_level ?? "independent_check",
        due_date: existing?.due_date ?? "",
        description: existing?.description ?? "",
      };
    }
    return initial;
  });
  const update = (t: DeliverableType, change: Partial<DeliverableRow>) => {
    setRows({ ...rows, [t]: { ...rows[t], ...change } });
  };
  const items = (): DeliverableInput[] =>
    types
      .filter((t) => rows[t].selected)
      .map((t) => ({
        deliverable_type: t,
        format: rows[t].format,
        review_level: rows[t].review_level,
        due_date: rows[t].due_date || null,
        description: orNull(rows[t].description),
        required: true,
      }));
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        saveDeliverables(items(), false);
      }}
      className="space-y-4"
      noValidate
    >
      <p className="text-sm text-slate-600">Choose what the client needs from this project.</p>
      <ul className="space-y-3">
        {types.map((t) => (
          <li key={t} className="rounded-lg border border-slate-200 p-3">
            <CheckboxField
              label={DELIVERABLE_LABELS[t]}
              checked={rows[t].selected}
              onChange={(v) => {
                update(t, { selected: v });
              }}
            />
            {rows[t].selected ? (
              <div className="mt-3 grid gap-3 sm:grid-cols-4">
                <SelectField
                  label="Format"
                  value={rows[t].format}
                  onChange={(v) => {
                    update(t, { format: v as DeliverableFormat });
                  }}
                  options={options(FORMAT_LABELS)}
                />
                <SelectField
                  label="Review level"
                  value={rows[t].review_level}
                  onChange={(v) => {
                    update(t, { review_level: v as ReviewLevel });
                  }}
                  options={options(REVIEW_LABELS)}
                />
                <TextField
                  label="Due date"
                  type="date"
                  value={rows[t].due_date}
                  onChange={(e) => {
                    update(t, { due_date: e.target.value });
                  }}
                />
                <TextField
                  label="Notes"
                  value={rows[t].description}
                  maxLength={300}
                  onChange={(e) => {
                    update(t, { description: e.target.value });
                  }}
                />
              </div>
            ) : null}
          </li>
        ))}
      </ul>
      <StepActions
        busy={busy}
        step={5}
        onSaveDraft={() => {
          saveDeliverables(items(), true);
        }}
      />
    </form>
  );
}

// ---- Step 6 -----------------------------------------------------------------------------

function UploadStep({
  project,
  onFinish,
  refresh,
}: {
  project: Project;
  onFinish: () => void;
  refresh: () => void;
}) {
  return (
    <div className="space-y-6">
      <p className="text-sm text-slate-600">
        Upload the site plan, roof plan, survey, existing electrical drawings, load profile, utility
        bill, equipment datasheets, photos and notes. You can save an incomplete project and add
        files later.
      </p>
      <ProjectFiles project={project} onUploaded={refresh} />
      <IntakeChecklist report={project.intake} />
      <div className="flex gap-2 border-t border-slate-100 pt-4">
        <Button onClick={onFinish}>Finish and open project</Button>
      </div>
    </div>
  );
}

// ---- Page -------------------------------------------------------------------------------

export function NewProjectPage() {
  const { membership } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const navigate = useNavigate();
  const qc = useQueryClient();
  const create = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      projectsApi.create(orgId, body as unknown as Parameters<typeof projectsApi.create>[1]),
    onSuccess: async (project) => {
      await qc.invalidateQueries({ queryKey: ["projects", orgId] });
      await projectsApi.update(orgId, project.id, { wizard_step: 2 });
      void navigate(`/projects/${project.id}/edit?step=2`);
    },
  });
  return (
    <>
      <h1 className="text-2xl font-semibold">New project</h1>
      <Stepper current={1} />
      <Card title="Step 1: Basic project data">
        {create.isError ? <Alert tone="error">{errorText(create.error)}</Alert> : null}
        <BasicStep
          project={null}
          busy={create.isPending}
          onSubmit={(body) => {
            create.mutate(body);
          }}
        />
      </Card>
    </>
  );
}

export function ProjectWizardPage() {
  const { membership } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const { projectId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const project = useQuery({
    queryKey: ["project", orgId, projectId],
    queryFn: () => projectsApi.get(orgId, projectId),
    enabled: Boolean(orgId && projectId),
  });
  const requested = Number(params.get("step"));
  const step = requested >= 1 && requested <= 6 ? requested : (project.data?.wizard_step ?? 1);

  const setProject = (p: Project) => {
    qc.setQueryData(["project", orgId, projectId], p);
  };
  const goTo = (next: number | "exit") => {
    if (next === "exit" || next > STEPS.length) {
      void navigate(`/projects/${projectId}`);
    } else {
      setParams({ step: String(next) });
      window.scrollTo(0, 0);
    }
  };

  const save = useMutation({
    mutationFn: async (args: {
      patch: ProjectUpdateInput;
      extra: (() => Promise<Project>) | null;
      exit: boolean;
    }) => {
      const nextStep = Math.min(step + 1, STEPS.length);
      let result = await projectsApi.update(orgId, projectId, {
        ...args.patch,
        wizard_step: args.exit ? step : nextStep,
      });
      if (args.extra) result = await args.extra();
      return result;
    },
    onSuccess: (p, args) => {
      setProject(p);
      void qc.invalidateQueries({ queryKey: ["projects", orgId] });
      goTo(args.exit ? "exit" : step + 1);
    },
  });
  const saveDeliverables = useMutation({
    mutationFn: async (args: { items: DeliverableInput[]; exit: boolean }) => {
      await projectsApi.replaceDeliverables(orgId, projectId, args.items);
      return projectsApi.update(orgId, projectId, { wizard_step: args.exit ? step : step + 1 });
    },
    onSuccess: (p, args) => {
      setProject(p);
      goTo(args.exit ? "exit" : step + 1);
    },
  });

  if (project.isPending) return <p className="text-slate-600">Loading project…</p>;
  if (project.isError) return <Alert tone="error">{errorText(project.error)}</Alert>;
  const p = project.data;
  const busy = save.isPending || saveDeliverables.isPending;
  const error = save.error ?? saveDeliverables.error;
  const onSave = (
    patch: ProjectUpdateInput,
    extra: (() => Promise<Project>) | null,
    exit: boolean,
  ) => {
    save.mutate({ patch, extra, exit });
  };

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-semibold">
          {p.project_number}: {p.name}
        </h1>
        <Link to={`/projects/${p.id}`} className="text-sm underline">
          Back to project
        </Link>
      </div>
      <Stepper current={step} projectId={p.id} />
      <Card title={`Step ${String(step)}: ${STEPS[step - 1] ?? ""}`}>
        {error ? (
          <div className="mb-4">
            <Alert tone="error">{errorText(error)}</Alert>
          </div>
        ) : null}
        {step === 1 ? (
          <BasicStep
            key={p.id}
            project={p}
            busy={busy}
            onSaveDraft={() => undefined}
            onSubmit={(body, exit) => {
              onSave(body, null, exit);
            }}
          />
        ) : step === 2 ? (
          <LocationStep project={p} save={onSave} busy={busy} onProject={setProject} />
        ) : step === 3 ? (
          <ElectricalStep project={p} save={onSave} busy={busy} />
        ) : step === 4 ? (
          <EquipmentStep project={p} save={onSave} busy={busy} />
        ) : step === 5 ? (
          <DeliverablesStep
            project={p}
            busy={busy}
            saveDeliverables={(items, exit) => {
              saveDeliverables.mutate({ items, exit });
            }}
          />
        ) : (
          <UploadStep
            project={p}
            refresh={() => {
              void qc.invalidateQueries({ queryKey: ["project", orgId, projectId] });
            }}
            onFinish={() => {
              goTo("exit");
            }}
          />
        )}
      </Card>
    </>
  );
}
