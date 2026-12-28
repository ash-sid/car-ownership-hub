import Link from "next/link";
import { notFound } from "next/navigation";
import { CarTabs, TABS, type TabId } from "@/components/CarTabs";
import { DeleteVehicleButton } from "@/components/DeleteVehicleButton";
import { FreeRepairs } from "@/components/FreeRepairs";
import { OtherBulletins } from "@/components/OtherBulletins";
import { GarageRecalls } from "@/components/GarageRecalls";
import { MaintenanceTab } from "@/components/MaintenanceTab";
import { OdometerTab } from "@/components/OdometerTab";
import { SpikeList } from "@/components/SpikeList";
import { ApiError } from "@/lib/api";
import { serverApi } from "@/lib/server-api";
import {
  vehicleName,
  type ComplaintSpike,
  type Maintenance,
  type OdometerReading,
  type ServiceLog,
  type ServiceType,
  type Vehicle,
  type VehicleCommunications,
  type VehicleRecalls,
} from "@/lib/types";

export const metadata = { title: "Your car | Car Ownership Hub" };


type TabData =
  | { tab: "recalls"; recalls: VehicleRecalls; communications: VehicleCommunications }
  | { tab: "maintenance"; status: Maintenance; logs: ServiceLog[]; types: ServiceType[] }
  | { tab: "odometer"; readings: OdometerReading[] }
  | { tab: "complaints"; spikes: ComplaintSpike[] };

async function loadTab(tab: TabId, base: string): Promise<TabData> {
  switch (tab) {
    case "recalls": {
      const [recalls, communications] = await Promise.all([
        serverApi<VehicleRecalls>(`${base}/recalls`),
        serverApi<VehicleCommunications>(`${base}/communications`),
      ]);
      return { tab, recalls, communications };
    }
    case "maintenance": {
      const [status, logs, types] = await Promise.all([
        serverApi<Maintenance>(`${base}/maintenance`),
        serverApi<ServiceLog[]>(`${base}/services`),
        serverApi<ServiceType[]>("garage/service-types"),
      ]);
      return { tab, status, logs, types };
    }
    case "odometer":
      return { tab, readings: await serverApi<OdometerReading[]>(`${base}/odometer`) };
    case "complaints":
      return { tab, spikes: await serverApi<ComplaintSpike[]>(`${base}/complaint-spikes`) };
  }
}

function renderTab(id: number, d: TabData) {
  switch (d.tab) {
    case "recalls":
      return (
        <div className="space-y-10">
          <GarageRecalls vehicleId={id} initial={d.recalls.recalls} notice={d.recalls.notice} />
          <FreeRepairs items={d.communications.free_repairs} />
          <OtherBulletins data={d.communications.other_communications} />
        </div>
      );
    case "maintenance":
      return <MaintenanceTab vehicleId={id} status={d.status} logs={d.logs} types={d.types} />;
    case "odometer":
      return <OdometerTab vehicleId={id} readings={d.readings} />;
    case "complaints":
      return (
        <section aria-labelledby="spikes">
          <h2 id="spikes" className="font-serif text-2xl font-bold">Recent jumps in complaints</h2>
          <p className="mb-4 mt-1 text-sm text-muted">Months when owners filed far more complaints than usual about one system. A rise in reports, not a confirmed defect. US complaints only.</p>
          <SpikeList spikes={d.spikes} />
        </section>
      );
  }
}

type Props = { params: Promise<{ id: string }>; searchParams: Promise<{ tab?: string }> };

export default async function CarPage({ params, searchParams }: Props) {
  const { id } = await params;
  const { tab: rawTab } = await searchParams;
  if (!/^\d+$/.test(id)) notFound();
  const tab: TabId = TABS.find((t) => t.id === rawTab)?.id ?? "recalls";
  const base = `garage/vehicles/${id}`;

  let car: Vehicle;
  let data: TabData;
  try {
    car = await serverApi<Vehicle>(base);
    data = await loadTab(tab, base);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) notFound();
    throw err;
  }
  const body = renderTab(car.id, data);
  return (
    <main className="mx-auto max-w-5xl space-y-6 px-4 py-10">
      <Link href="/garage" className="inline-flex min-h-11 items-center text-sm font-semibold text-accent underline">Back to your garage</Link>
      <header>
        <h1 className="font-serif text-3xl font-bold sm:text-4xl">{car.nickname ?? vehicleName(car)}</h1>
        <p className="text-muted">{[car.nickname ? vehicleName(car) : null, car.vin ? `VIN ${car.vin}` : null].filter(Boolean).join(", ")}</p>
      </header>
      <CarTabs carId={car.id} current={tab} />
      {body}
      <DeleteVehicleButton id={car.id} name={car.nickname ?? vehicleName(car)} />
    </main>
  );
}
