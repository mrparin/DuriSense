type FarmChoice = { id: string; name: string; simulated?: boolean };

const LAST_FARM = "durisense.last-farm";

/** The farm to open a page with: the one that was chosen last in this browser, or else the first. */
export function farmToOpen(farms: FarmChoice[]): string {
  let last: string | null = null;
  try {
    last = window.localStorage.getItem(LAST_FARM);
  } catch {
    // A browser may refuse to store anything. The pages work without it.
  }
  return (farms.find((farm) => farm.id === last) ?? farms[0])?.id ?? "";
}

export function rememberFarm(farmId: string): void {
  try {
    window.localStorage.setItem(LAST_FARM, farmId);
  } catch {
    // As above.
  }
}

/** For lists that can only hold text. */
export const farmLabel = (farm: FarmChoice) => (farm.simulated ? `${farm.name} (ข้อมูลจำลอง)` : farm.name);
