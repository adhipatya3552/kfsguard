import {
  IconPlayerPlay, IconArchive, IconArrowDown, IconArrowUp, IconArrowsDiff, IconBuildingBank, IconChecklist,
  IconChevronDown, IconDownload, IconEdit, IconFileText, IconLock, IconActivity,
  IconScan, IconAdjustmentsHorizontal, IconShieldCheck, IconTrendingUp,
} from "@tabler/icons-react";

const icons = {
  play: IconPlayerPlay, archive: IconArchive, down: IconArrowDown, up: IconArrowUp, compare: IconArrowsDiff,
  bank: IconBuildingBank, checklist: IconChecklist, chevron: IconChevronDown,
  download: IconDownload, edit: IconEdit, file: IconFileText, lock: IconLock,
  pulse: IconActivity, scan: IconScan, settings: IconAdjustmentsHorizontal,
  shield: IconShieldCheck, trend: IconTrendingUp,
};

export default function Icon({ name }: { name: keyof typeof icons }) {
  const Glyph = icons[name];
  return <Glyph aria-hidden="true" size={20} stroke={1.8} />;
}
