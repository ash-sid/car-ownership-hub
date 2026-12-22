import Link from "next/link";
import { notFound } from "next/navigation";
import { DeleteVehicleButton } from "@/components/DeleteVehicleButton";
import { GarageRecalls } from "@/components/GarageRecalls";
import { ApiError } from "@/lib/api";
import { serverApi } from "@/lib/server-api";
import { vehicleName, type Vehicle, type VehicleRecalls } from "@/lib/types";

export const metadata = { title: "Your car | Car Ownership Hub" };

export default async function CarPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^\d+$/.test(id)) notFound();
  let car: Vehicle;
  let recalls: VehicleRecalls;
  try {
    [car, recalls] = await Promise.all([
      serverApi<Vehicle>(`garage/vehicles/${id}`),
      serverApi<VehicleRecalls>(`garage/vehicles/${id}/recalls`),
    ]);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) notFound();
    throw err;
  }
  return (
    <main className="mx-auto max-w-5xl space-y-8 px-4 py-10">
      <Link href="/garage" className="inline-flex min-h-11 items-center text-sm font-semibold text-accent underline">Back to your garage</Link>
      <header>
        <h1 className="font-serif text-3xl font-bold sm:text-4xl">{car.nickname ?? vehicleName(car)}</h1>
        <p className="text-muted">{car.nickname ? `${vehicleName(car)}` : ""}{car.vin ? ` VIN ${car.vin}` : ""}</p>
      </header>
      <GarageRecalls vehicleId={car.id} initial={recalls.recalls} notice={recalls.notice} />
      <DeleteVehicleButton id={car.id} name={car.nickname ?? vehicleName(car)} />
    </main>
  );
}
