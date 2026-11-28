"""Kerning of a compiled file by OpenType rules — to check the export.

    kern = GposKerning(TTFont(path)); kern.value(“A”, “V”)

Lookups of the kern feature are added; inside a lookup the first
subtable covering the pair fires (format 1 — if a second glyph record is found,
format 2 — always when the first glyph is in coverage).
"""


class GposKerning:
    def __init__(self, font):
        self.lookups = []
        if "GPOS" not in font:
            return
        gpos = font["GPOS"].table
        lookup_indices = set()
        for record_obj in gpos.FeatureList.FeatureRecord:
            if record_obj.FeatureTag == "kern":
                lookup_indices.update(record_obj.Feature.LookupListIndex)
        for i in sorted(lookup_indices):
            lookup = gpos.LookupList.Lookup[i]
            subtables = []
            for st in lookup.SubTable:
                if lookup.LookupType == 9:
                    st = st.ExtSubTable
                if st.LookupType if hasattr(st, "LookupType") else None:
                    pass
                subtables.append(self._prepare(st))
            self.lookups.append(subtables)

    @staticmethod
    def _prepare(st):
        coverage_set = set(st.Coverage.glyphs)
        if st.Format == 1:
            pair_dict = {}
            for first_glyph, pair_set in zip(st.Coverage.glyphs, st.PairSet):
                for record_obj in pair_set.PairValueRecord:
                    v = record_obj.Value1.XAdvance if record_obj.Value1 is not None and hasattr(record_obj.Value1, "XAdvance") else 0
                    pair_dict[(first_glyph, record_obj.SecondGlyph)] = v or 0
            return (1, coverage_set, pair_dict)
        class1_defs = st.ClassDef1.classDefs if st.ClassDef1 else {}
        class2_defs = st.ClassDef2.classDefs if st.ClassDef2 else {}
        value_rows = []
        for record_obj in st.Class1Record:
            row_items = []
            for rec in record_obj.Class2Record:
                v = rec.Value1.XAdvance if rec.Value1 is not None and hasattr(rec.Value1, "XAdvance") else 0
                row_items.append(v or 0)
            value_rows.append(row_items)
        return (2, coverage_set, (class1_defs, class2_defs, value_rows))

    def value(self, left, right):
        result_obj = 0
        for subtables in self.lookups:
            for kind_code, coverage_set, pair_data in subtables:
                if left not in coverage_set:
                    continue
                if kind_code == 1:
                    if (left, right) in pair_data:
                        result_obj += pair_data[(left, right)]
                        break
                    continue
                class1_defs, class2_defs, value_rows = pair_data
                result_obj += value_rows[class1_defs.get(left, 0)][class2_defs.get(right, 0)]
                break
        return result_obj
