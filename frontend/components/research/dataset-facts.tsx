import { formatDay } from "@/lib/thai-date";
import { INTERVAL_LABELS, type ResearchDataset } from "./research-labels";

export function DatasetFacts({ dataset }: { dataset: ResearchDataset }) {
  return (
    <dl className="research-facts">
      <div><dt>ช่วงเวลา</dt><dd>{formatDay(dataset.start_date)} ถึง {formatDay(dataset.end_date)}</dd></div>
      <div><dt>ความละเอียด</dt><dd>{INTERVAL_LABELS[dataset.interval_bucket] ?? dataset.interval_bucket}</dd></div>
      <div><dt>สวนที่อนุญาตตอนนี้</dt><dd>{dataset.farm_count} สวน</dd></div>
      <div className="research-facts__wide"><dt>ข้อมูลที่ใช้</dt><dd>{dataset.metric_labels.join(", ")}</dd></div>
    </dl>
  );
}
