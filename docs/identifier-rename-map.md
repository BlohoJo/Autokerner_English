# Identifier rename map (Cyrillic → English)

This document records how the Cyrillic (Russian) Python identifiers of the original Autokerner
code base were renamed to English on the `translate-to-english` branch. It is a reference only;
it is not part of any release archive (`tools/package_release.py` lists shipped files explicitly).

## Scope and rules

- 733 distinct identifiers, 17132 occurrences, renamed in every tracked `.py` file: `autokerner/`,
  `editions/fontlab9/autokerner/`, `tests/`, `tools/`, `testing/`; `dist/Autokerner.py` and
  `dist/Autokerner9.py` were rebuilt with the project build scripts. The JavaScript in `web/` never
  contained Cyrillic identifiers (only text, which was translated earlier).
- The map is global and injective: the same Cyrillic name always becomes the same English name, and
  no two Cyrillic names share an English name.
- No new name collides with any Latin identifier that already existed in the code base, with a
  Python keyword or builtin, or with a module name. Where the natural English word was already in
  use (e.g. `name`, `key`, `code`, `width`, `result`), a qualified form was chosen instead
  (`gname`, `pair_key`, `codepoint`, `adv_width`, `res`).
- Style is preserved: leading underscores kept, `ALL_CAPS` constants stay `ALL_CAPS`, camelCase
  originals became snake_case. Single-letter throw-away variables (`л`, `п`, `к`, `з`, …) got short
  neutral names (`lhs`, `rhs`, `elem`, `rec`, …) because the same letter is used for different
  things in different functions.
- The rename was done on the token stream (`tokenize`, NAME tokens only), never by text search and
  replace, so string literals and comments were not touched. A structural check (AST and token
  stream of the original with identifiers mapped through this table and string literals masked)
  is identical for all 70 Python files.

## Names deliberately kept (data, not identifiers)

- Dict keys and cache keys used as data: `"слева"`, `"снизу"` (kerning.py), `"штамб"` and the
  letter sets in spacing.py, the feature keys in zero.py, `"срезы"` in tests.
- Cyrillic glyph/test data: `report.CONTROL_PAIRS`, `outcome.DEFAULT_TEXT`, proof texts in
  `tools/proof.py`, test glyph names such as `"Hя"`, the file-name regex in export.py, letters
  quoted as examples in docstrings, and the `"Применить"` heuristic in the FontLab 8 test script
  that detects an untranslated upstream UI.
- Option / JSON / QSettings keys, exported file keys and public API names (`autokerner.web`) were
  already Latin and are unchanged.

## String-coupled case handled on both sides

- `spacing._Measure.__slots__` listed attribute names as strings (`"имя"`, `"код"`, `"группа"`,
  `"группаСправа"`, `"белоеСлева"`, `"белоеСправа"`, `"высотаСлева"`, `"высотаСправа"`,
  `"безКода"`). These are internal attribute names, never persisted or exported, so the strings
  were renamed together with the attribute accesses using the same map. No `getattr`/`setattr`,
  `__dict__`, `locals()`/`globals()` or `**kwargs`-from-config use of a Cyrillic name exists.

## Full map

Sorted by number of occurrences.

| Cyrillic | English | Uses | Files |
|---|---|---:|---|
| `п` | `rhs` | 649 | auto.py, export.py, fontfile.py, fontlab_bridge.py … |
| `л` | `lhs` | 594 | auto.py, export.py, fontfile.py, fontlab_bridge.py … |
| `имя` | `gname` | 476 | auto.py, build_fontlab_script.py, build_web.py, compare_reference.py … |
| `к` | `elem` | 439 | auto.py, compare_reference.py, fontfile.py, fontlab_bridge.py … |
| `з` | `rec` | 362 | build_web.py, fontfile.py, fontlab_ui.py, gpos_kerning.py … |
| `вышло` | `res` | 295 | auto.py, fontfile.py, fontlab_bridge.py, geometry.py … |
| `знаки` | `glyph_list` | 198 | export.py, fontfile.py, fontlab_bridge.py, kerning.py … |
| `знак` | `gl` | 192 | auto.py, fontlab_bridge.py, fontlab_ui.py, kerning.py … |
| `вид` | `kind_code` | 189 | fontfile.py, fontlab_bridge.py, fontlab_ui.py, geometry.py … |
| `ф` | `shp` | 179 | compare_reference.py, fontlab_bridge.py, fontlab_ui.py, kerning.py … |
| `г` | `grp` | 158 | auto.py, fontlab_bridge.py, kerning.py, spacing.py … |
| `ключ` | `pair_key` | 156 | auto.py, compare_reference.py, export.py, fontfile.py … |
| `код` | `codepoint` | 149 | fontlab_ui.py, kerning.py, model.py, otf.py … |
| `рост` | `xh` | 146 | fontlab_bridge.py, kerning.py, otf.py, spacing.py … |
| `ширина` | `adv_width` | 138 | auto.py, fontfile.py, fontlab_bridge.py, fontlab_ui.py … |
| `рамка` | `bbox_rect` | 136 | geometry.py, spacing.py, test_options.py, test_outcome.py … |
| `с` | `val` | 129 | auto.py, fontlab_ui.py, kerning.py, spacing.py … |
| `профиль` | `prof` | 124 | geometry.py, kerning.py, spacing.py, test_options.py |
| `пары` | `pair_dict` | 122 | fontfile.py, fontlab_bridge.py, fontlab_ui.py, gpos_kerning.py … |
| `было` | `prev_val` | 120 | fontlab_ui.py, kerning.py, outcome.py, proof.py … |
| `поля` | `side_values` | 120 | fontlab_ui.py, kerning.py, spacing.py, test_options.py … |
| `коды` | `codepoints` | 116 | fontlab_bridge.py, fontlab_ui.py, kerning.py, model.py … |
| `мастер` | `cur_master` | 115 | auto.py, fontlab_ui.py, proof.py, synthetic.py … |
| `ряд` | `row_items` | 111 | auto.py, compare_reference.py, fontfile.py, fontlab_bridge.py … |
| `план` | `cur_plan` | 110 | auto.py, fontlab_bridge.py, fontlab_ui.py, report.py … |
| `текст` | `text_str` | 110 | auto.py, build_fontlab_script.py, export.py, fontlab_bridge.py … |
| `м` | `mst` | 108 | compare_reference.py, fontlab_ui.py, kerning.py, spacing.py … |
| `основа` | `base_item` | 102 | export.py, kerning.py, spacing.py, web.py |
| `предел` | `row_limit` | 102 | kerning.py, spacing.py |
| `капитель` | `small_caps` | 101 | fontlab_bridge.py, kerning.py, otf.py, spacing.py … |
| `итог` | `result_obj` | 99 | auto.py, compare_reference.py, fontfile.py, fontlab_ui.py … |
| `прямоугольник` | `rect_contour` | 99 | synthetic.py, test_composite_spacing.py, test_options.py, test_outcome.py |
| `свои` | `own_pairs` | 94 | export.py, fontfile.py, fontlab_bridge.py, fontlab_ui.py … |
| `значения` | `value_rows` | 93 | fontfile.py, fontlab_ui.py, gpos_kerning.py, kerning.py … |
| `слева` | `left_xs` | 89 | geometry.py, kerning.py, spacing.py, test_geometry.py |
| `справа` | `right_xs` | 89 | geometry.py, kerning.py, spacing.py, test_geometry.py |
| `до` | `upto` | 88 | fontlab_ui.py, kerning.py |
| `имена` | `name_set` | 88 | fontfile.py, fontlab_bridge.py, fontlab_ui.py, kerning.py … |
| `точки` | `pts` | 85 | fontlab_bridge.py, geometry.py, otf.py, proof.py … |
| `номер` | `seq_no` | 80 | auto.py, export.py, fontfile.py, fontlab_bridge.py … |
| `слой` | `layer_obj` | 79 | fontlab_bridge.py, proof.py |
| `верх` | `top_y` | 76 | fontlab_ui.py, geometry.py, kerning.py, spacing.py … |
| `р` | `rgt` | 76 | auto.py, fontlab_ui.py, kerning.py, spacing.py |
| `числа` | `values_per_master` | 75 | auto.py, fontfile.py, fontlab_bridge.py, kerning.py … |
| `вне` | `off_curve` | 74 | fontlab_bridge.py, fontlab_ui.py, geometry.py, kerning.py … |
| `т` | `tok` | 72 | fontfile.py, fontlab_bridge.py, geometry.py, kerning.py … |
| `шрифт` | `font_obj` | 72 | fontfile.py, fontlab_bridge.py, fontlab_ui.py, otf.py … |
| `наклон` | `slant_angle` | 70 | fontlab_bridge.py, kerning.py, otf.py, spacing.py … |
| `запись` | `record_obj` | 69 | fontfile.py, gpos_kerning.py, otf.py, web.py |
| `поле` | `sidebearing` | 69 | fontlab_ui.py, proof.py, spacing.py, test_options.py |
| `команда` | `command` | 68 | geometry.py, zero.py |
| `порог` | `threshold_val` | 68 | kerning.py, spacing.py |
| `мастера` | `master_list` | 66 | compare_reference.py, fontlab_bridge.py, fontlab_ui.py, test_options.py … |
| `ряды` | `edit_rows` | 66 | fontlab_ui.py, kerning.py, zero.py |
| `стало` | `next_val` | 66 | fontlab_ui.py, outcome.py, proof.py, report.py … |
| `перо` | `pen` | 65 | fontfile.py, fontlab_bridge.py, fontlab_ui.py, geometry.py … |
| `тело` | `body_commands` | 65 | build_web.py, fontfile.py, kerning.py, spacing.py |
| `б` | `ib` | 64 | fontlab_ui.py, kerning.py, spacing.py, test_options.py … |
| `зазор` | `clearance_val` | 64 | kerning.py |
| `сырое` | `raw_gap_val` | 62 | kerning.py |
| `классы` | `class_set` | 61 | fontfile.py, fontlab_bridge.py, fontlab_ui.py, kerning.py … |
| `начало` | `start_time` | 60 | fontlab_ui.py, geometry.py, zero.py |
| `шаг` | `line_step` | 60 | fontlab_ui.py, kerning.py, spacing.py, zero.py |
| `куски` | `chunks` | 58 | fontlab_ui.py, kerning.py, spacing.py |
| `новыйL` | `new_left` | 58 | spacing.py |
| `новыйR` | `new_right` | 58 | spacing.py |
| `таблица` | `kern_table_obj` | 58 | fontfile.py, fontlab_ui.py, test_fontfile.py |
| `снимок` | `snapshot_obj` | 56 | fontlab_bridge.py, fontlab_ui.py |
| `планы` | `plan_list` | 55 | auto.py, test_options.py |
| `прежний` | `previous_owner` | 54 | fontfile.py, fontlab_bridge.py, fontlab_ui.py, outcome.py … |
| `плохо` | `errors_list` | 53 | fontfile.py, fontlab_ui.py, test_fontfile.py, web.py |
| `н` | `idx` | 52 | fontlab_bridge.py, geometry.py, kerning.py, spacing.py |
| `есть` | `has_any` | 51 | fontfile.py, fontlab_bridge.py, fontlab_ui.py, spacing.py … |
| `пробел` | `space_widths` | 51 | auto.py, fontlab_ui.py, spacing.py, synthetic.py … |
| `формы` | `shape_list` | 51 | kerning.py, spacing.py, test_options.py, zero.py |
| `кисть` | `painter` | 50 | fontlab_ui.py |
| `левый` | `is_left` | 50 | kerning.py, outcome.py, report.py, spacing.py … |
| `о` | `ob` | 49 | auto.py, fontlab_ui.py, test_options.py, zero.py |
| `группа` | `group_id` | 48 | spacing.py |
| `кандидаты` | `candidate_list` | 48 | kerning.py, spacing.py |
| `отчёт` | `report_obj` | 47 | report.py, test_outcome.py, test_report.py, web.py |
| `высота` | `height_val` | 46 | fontlab_ui.py, spacing.py |
| `кнопка` | `button_obj` | 46 | fontlab_ui.py |
| `от` | `y_min` | 46 | kerning.py |
| `своё` | `own_rule` | 46 | auto.py, kerning.py, spacing.py |
| `цифры` | `is_digit` | 46 | kerning.py, spacing.py, test_options.py, test_outcome.py |
| `число` | `kern_value` | 45 | export.py, fontfile.py, fontlab_bridge.py, kerning.py |
| `выбраны` | `selected_list` | 44 | fontlab_bridge.py, fontlab_ui.py |
| `и` | `exc` | 44 | kerning.py, spacing.py |
| `край` | `edge` | 44 | fontlab_ui.py, kerning.py, spacing.py |
| `мат` | `matrix_obj` | 44 | kerning.py, test_options.py |
| `свой` | `own_shift` | 44 | fontfile.py, fontlab_bridge.py, fontlab_ui.py, test_options.py … |
| `ч` | `qty` | 44 | fontlab_bridge.py, fontlab_ui.py, kerning.py, spacing.py |
| `окно` | `dialog` | 43 | fontlab_ui.py, test_options.py |
| `базы` | `component_bases_list` | 42 | outcome.py, spacing.py, test_outcome.py |
| `допуск` | `tolerance` | 42 | kerning.py, spacing.py, zero.py |
| `записано` | `written_counts` | 42 | fontlab_bridge.py, fontlab_ui.py, web.py |
| `место` | `placement_val` | 42 | auto.py, fontfile.py, fontlab_bridge.py, fontlab_ui.py … |
| `по_мастерам` | `per_master_dict` | 42 | auto.py, fontfile.py, fontlab_bridge.py, fontlab_ui.py … |
| `жир` | `stem_weight` | 41 | synthetic.py, test_options.py, test_outcome.py, test_report.py … |
| `регистр` | `letter_case` | 41 | kerning.py, spacing.py, test_options.py, zero.py |
| `запрос` | `query_string` | 40 | fontlab_ui.py, web.py |
| `матрицы` | `matrix_list` | 40 | auto.py, kerning.py |
| `мера` | `measured_height` | 40 | kerning.py, spacing.py |
| `после` | `after_master` | 39 | fontfile.py, fontlab_ui.py, test_fontfile.py, test_outcome.py … |
| `цель` | `dock_target` | 39 | fontlab_ui.py, spacing.py, test_outcome.py |
| `левые` | `left_cluster` | 38 | fontfile.py, kerning.py, spacing.py, test_options.py |
| `низ` | `bottom_layout` | 38 | fontlab_ui.py, geometry.py, kerning.py, spacing.py … |
| `обычный` | `usual_clearance` | 38 | kerning.py |
| `строки` | `fea_lines` | 38 | export.py, fontlab_ui.py, kerning.py, proof.py … |
| `э` | `screen_rect` | 38 | compare_reference.py, fontlab_ui.py |
| `места` | `placements` | 37 | auto.py, fontlab_ui.py, kerning.py, outcome.py … |
| `края` | `screen_edges` | 36 | fontlab_ui.py, kerning.py, spacing.py |
| `кусок` | `chunk` | 36 | fontlab_ui.py, kerning.py, spacing.py |
| `правый` | `right_name` | 36 | outcome.py, report.py, spacing.py, test_report.py |
| `фл` | `left_glyph_data` | 36 | kerning.py |
| `эталоны` | `reference_values` | 36 | spacing.py |
| `база` | `base_shift` | 34 | fontfile.py, fontlab_bridge.py, fontlab_ui.py, kerning.py … |
| `галка` | `checkbox` | 34 | fontlab_ui.py |
| `команды` | `pen_commands` | 34 | fontlab_bridge.py, geometry.py, synthetic.py, test_geometry.py |
| `сторона` | `class_side` | 34 | fontlab_bridge.py, fontlab_ui.py, spacing.py |
| `тысячная` | `unit_scale` | 34 | kerning.py |
| `контуры` | `shifted_contours` | 33 | model.py, otf.py, spacing.py, test_geometry.py … |
| `правки` | `metric_edits` | 33 | auto.py, fontfile.py, fontlab_ui.py |
| `просвет` | `total_white` | 33 | kerning.py, spacing.py, test_outcome.py |
| `часть` | `law_part` | 33 | kerning.py, test_options.py |
| `буквы` | `sample_letters` | 32 | fontlab_ui.py, spacing.py, test_options.py, zero.py |
| `в` | `wht` | 32 | spacing.py |
| `веса` | `master_weights` | 32 | auto.py, kerning.py, report.py, test_options.py |
| `пара` | `kern_pair` | 32 | fontlab_bridge.py, fontlab_ui.py, kerning.py |
| `прямая` | `straight_glyph` | 32 | spacing.py |
| `части` | `reason_parts` | 32 | build_fontlab_script.py, fontlab_ui.py, kerning.py, spacing.py |
| `кернинг` | `kern_options` | 31 | auto.py, fontfile.py, fontlab_bridge.py, fontlab_ui.py … |
| `конец` | `curve_end` | 31 | fontlab_bridge.py, fontlab_ui.py, geometry.py, otf.py |
| `замеры` | `measurements` | 30 | spacing.py |
| `опоры` | `stem_anchors` | 30 | auto.py |
| `хвост` | `filename_suffix` | 30 | export.py, kerning.py, spacing.py |
| `глубина` | `recursion_depth` | 29 | auto.py, fontfile.py, fontlab_bridge.py, kerning.py … |
| `правка` | `spacing_edit` | 29 | model.py, report.py, test_options.py |
| `сдвиги` | `x_shifts` | 29 | fontfile.py, fontlab_bridge.py, test_options.py |
| `форма` | `glyph_shape_fn` | 29 | kerning.py, test_options.py, zero.py |
| `закон` | `kern_law_obj` | 28 | auto.py, kerning.py, test_options.py |
| `запасы` | `slack_values` | 28 | kerning.py, test_options.py |
| `основы` | `base_codes` | 28 | spacing.py |
| `пол` | `floor_value` | 28 | kerning.py |
| `пункт` | `table_item` | 28 | fontlab_ui.py |
| `ширины` | `advance_widths` | 28 | fontlab_bridge.py, otf.py, spacing.py, test_fontfile.py … |
| `эталон` | `reference_glyph` | 28 | compare_reference.py, kerning.py, spacing.py, test_reference.py |
| `штамб` | `stem_value` | 27 | auto.py, spacing.py, test_options.py, zero.py |
| `доля` | `fraction` | 26 | kerning.py, spacing.py, zero.py |
| `карточки` | `cards` | 26 | fontlab_ui.py |
| `кп` | `right_class_id` | 26 | fontlab_bridge.py, kerning.py |
| `метка` | `label_widget` | 26 | fontlab_ui.py, spacing.py |
| `модель` | `model_coeffs` | 26 | zero.py |
| `набор` | `pair_set` | 26 | fontfile.py, fontlab_bridge.py, gpos_kerning.py, otf.py … |
| `нули` | `zero_masters` | 26 | auto.py, kerning.py, zero.py |
| `плотЛ` | `density_left` | 26 | spacing.py |
| `плотП` | `density_right` | 26 | spacing.py |
| `подсказка` | `tooltip` | 26 | fontlab_ui.py |
| `с_нуля` | `from_zero_active` | 26 | spacing.py |
| `текущий` | `current_segment` | 26 | geometry.py |
| `точка` | `point` | 26 | fontlab_ui.py, spacing.py, test_fontfile.py, web.py |
| `угадано` | `guessed_targets` | 26 | spacing.py, test_options.py |
| `усечено` | `truncated_count` | 25 | fontlab_bridge.py, kerning.py, outcome.py, web.py |
| `блок` | `group_box` | 24 | fontlab_ui.py |
| `верхи` | `top_coords` | 24 | kerning.py, spacing.py |
| `выбор` | `chosen_variant` | 24 | kerning.py |
| `картинка` | `pixmap` | 24 | fontlab_ui.py, proof.py |
| `кл` | `left_class_id` | 24 | fontlab_bridge.py, kerning.py |
| `лк` | `left_is_class` | 24 | fontlab_bridge.py, fontlab_ui.py |
| `масштаб` | `scale_factor` | 24 | fontlab_ui.py, proof.py, spacing.py |
| `отступы` | `depths` | 24 | spacing.py |
| `пк` | `right_is_class` | 24 | fontlab_bridge.py, fontlab_ui.py |
| `поправки` | `adjustments` | 24 | kerning.py, spacing.py |
| `сдвигЛ` | `shift_left` | 24 | spacing.py |
| `сдвигП` | `shift_right` | 24 | spacing.py |
| `ц` | `dgt` | 24 | kerning.py |
| `лист` | `page_widget` | 23 | fontlab_ui.py, proof.py |
| `папка` | `folder_path` | 23 | build_web.py, fontlab_ui.py, test_build.py, test_outcome.py |
| `правые` | `right_ordered` | 23 | fontfile.py, kerning.py, spacing.py |
| `в_пределе` | `clamped_shift` | 22 | spacing.py |
| `вес` | `weight_value` | 22 | compare_reference.py, spacing.py, test_options.py, test_outcome.py |
| `видно` | `visible_state` | 22 | fontlab_ui.py, kerning.py |
| `мм` | `test_masters` | 22 | test_outcome.py |
| `ошибка` | `error_msg` | 22 | fontfile.py, fontlab_ui.py |
| `список` | `combo_box` | 22 | fontlab_ui.py |
| `тихо` | `quiet_threshold` | 22 | kerning.py |
| `фин` | `end_point` | 22 | geometry.py |
| `цифрыИ` | `figure_indices` | 22 | kerning.py |
| `сдвиг` | `skew_offset` | 21 | geometry.py, spacing.py, test_outcome.py |
| `граница` | `boundary_value` | 20 | kerning.py, spacing.py |
| `заметки` | `notes_list` | 20 | fontlab_ui.py |
| `запас` | `reserve_value` | 20 | kerning.py |
| `карман` | `pocket_size` | 20 | kerning.py |
| `кегль` | `font_size` | 20 | fontlab_ui.py, kerning.py, proof.py |
| `контур` | `contour_obj` | 20 | fontlab_bridge.py, fontlab_ui.py, geometry.py, test_fontfile.py … |
| `ниже` | `below_threshold` | 20 | kerning.py |
| `с_нуля_вышло` | `from_zero_result` | 20 | spacing.py |
| `сейчас` | `current_state` | 20 | fontlab_ui.py |
| `ячейки` | `cell_texts` | 20 | fontlab_ui.py, kerning.py |
| `стек` | `stack` | 19 | fontfile.py |
| `белоеСлева` | `white_left_side` | 18 | spacing.py |
| `белоеСправа` | `white_right_side` | 18 | spacing.py |
| `группаСправа` | `right_group` | 18 | spacing.py |
| `кодГлифа` | `glyph_code` | 18 | spacing.py |
| `наклоны` | `slants` | 18 | kerning.py |
| `норма` | `norm` | 18 | spacing.py |
| `огибающая` | `envelope_values` | 18 | spacing.py |
| `отступ` | `margin` | 18 | fontlab_ui.py |
| `представители` | `representatives` | 18 | kerning.py |
| `рукописный` | `is_cursive` | 18 | spacing.py, zero.py |
| `слово` | `word` | 18 | fontlab_ui.py |
| `состав` | `composition` | 18 | fontlab_bridge.py, kerning.py |
| `сохр` | `kept_kern` | 18 | test_outcome.py |
| `столбец` | `column_layout` | 18 | fontlab_ui.py, kerning.py |
| `сторож` | `guard_dict` | 18 | kerning.py |
| `точность` | `precision_val` | 18 | kerning.py |
| `файлы` | `file_list` | 18 | export.py, fontlab_ui.py, test_outcome.py, web.py |
| `фигура` | `shape_obj` | 18 | fontlab_bridge.py |
| `подтаблицы` | `subtables` | 17 | fontfile.py, gpos_kerning.py |
| `вопрос` | `dialog_box` | 16 | fontlab_ui.py |
| `высотаСлева` | `left_height` | 16 | spacing.py |
| `выше` | `above` | 16 | kerning.py |
| `габарит` | `width_span` | 16 | kerning.py |
| `значение` | `val_at` | 16 | fontlab_ui.py, test_options.py |
| `имена_л` | `left_names` | 16 | export.py, fontlab_bridge.py |
| `имена_п` | `right_names` | 16 | export.py, fontlab_bridge.py |
| `имя_основы` | `base_name` | 16 | spacing.py |
| `класс` | `class_id` | 16 | kerning.py |
| `общая` | `even` | 16 | spacing.py |
| `отрезки` | `segments_list` | 16 | zero.py |
| `память` | `cache_dict` | 16 | fontlab_bridge.py |
| `поля_р` | `sidebearings_ref` | 16 | spacing.py |
| `промежуток` | `gap` | 16 | fontlab_ui.py, zero.py |
| `профили` | `profiles_dict` | 16 | spacing.py |
| `разница` | `difference` | 16 | kerning.py, report.py, spacing.py |
| `сверх` | `excess` | 16 | kerning.py |
| `старт` | `start_point` | 16 | geometry.py |
| `тонко` | `fine_layout` | 16 | fontlab_ui.py |
| `чернила` | `ink` | 16 | spacing.py, zero.py |
| `ш` | `sixteenth` | 16 | build_web.py, geometry.py, test_texts.py, zero.py |
| `эталоны_ровно` | `references_exact` | 16 | spacing.py |
| `КОРЕНЬ` | `TEST_ROOT` | 15 | build_fontlab_script.py, build_web.py, test_reference.py |
| `буфер` | `buffer` | 15 | export.py, fontfile.py, test_fontfile.py |
| `правило` | `rule_copy` | 15 | auto.py, test_options.py |
| `путь` | `file_path` | 15 | export.py, fontlab_ui.py, proof.py, test_build.py |
| `составные` | `composites` | 15 | fontlab_bridge.py, otf.py, spacing.py |
| `без_расстановки` | `unspaced_master` | 14 | test_options.py |
| `бюджет` | `budget` | 14 | kerning.py |
| `главный` | `main_layout` | 14 | fontlab_ui.py |
| `знакиИ` | `separator_indices` | 14 | kerning.py |
| `иначе` | `fallback` | 14 | fontlab_ui.py |
| `кап` | `is_cap` | 14 | spacing.py, test_options.py |
| `мед` | `median_value` | 14 | kerning.py, spacing.py |
| `надо` | `expected_val` | 14 | fontfile.py, fontlab_ui.py, verify_export.py, web.py |
| `номерЛ` | `left_class_nums` | 14 | kerning.py |
| `номерП` | `right_class_nums` | 14 | kerning.py |
| `общие` | `shared` | 14 | auto.py, fontfile.py |
| `оценки` | `estimates` | 14 | zero.py |
| `примеры` | `examples` | 14 | fontlab_ui.py |
| `прописная` | `uppercase_ref` | 14 | spacing.py |
| `сТенью` | `with_shadow` | 14 | kerning.py |
| `своя` | `own_letter` | 14 | spacing.py |
| `сегменты` | `line_segments` | 14 | geometry.py |
| `середина` | `middle_index` | 14 | geometry.py, spacing.py |
| `сетка` | `grid_layout` | 14 | fontlab_ui.py |
| `строк` | `num_rows` | 14 | geometry.py, test_geometry.py |
| `четыре` | `four_features` | 14 | zero.py |
| `шаблон` | `pattern_re` | 14 | fontlab_ui.py |
| `порядок` | `order_fn` | 13 | fontfile.py, kerning.py, otf.py, test_fontfile.py |
| `а` | `ia` | 12 | kerning.py, test_options.py |
| `верх_л` | `top_left` | 12 | kerning.py |
| `верх_п` | `top_right` | 12 | kerning.py |
| `всего` | `total_count` | 12 | fontlab_ui.py, kerning.py, spacing.py |
| `высоты` | `height_values` | 12 | spacing.py |
| `выступ` | `overshoot_amount` | 12 | spacing.py |
| `группаЛ` | `left_group` | 12 | spacing.py |
| `группаП` | `group_right` | 12 | spacing.py |
| `данные` | `pair_data` | 12 | build_web.py, fontfile.py, gpos_kerning.py, test_fontfile.py |
| `заголовок` | `card_title` | 12 | fontlab_ui.py |
| `замена` | `replacement` | 12 | fontlab_ui.py |
| `занято` | `taken_names` | 12 | fontlab_bridge.py, kerning.py |
| `исключения` | `exceptions_list` | 12 | kerning.py |
| `колено` | `knee_threshold` | 12 | kerning.py |
| `край_п` | `right_edge` | 12 | spacing.py |
| `крупно` | `card_main` | 12 | fontlab_ui.py |
| `лучшие` | `top_changes` | 12 | report.py |
| `лучший` | `best_snap` | 12 | fontlab_ui.py |
| `матрица` | `kern_matrix` | 12 | auto.py, kerning.py |
| `нл` | `left_class_num` | 12 | kerning.py |
| `новые` | `new_records` | 12 | fontfile.py, test_fontfile.py |
| `нормы` | `norms` | 12 | spacing.py |
| `нп` | `right_class_num` | 12 | kerning.py |
| `образец` | `sample_shape` | 12 | kerning.py, test_options.py |
| `образцы` | `samples_dict` | 12 | kerning.py, zero.py |
| `оп` | `op_code` | 12 | fontfile.py |
| `под` | `below_body` | 12 | kerning.py |
| `подписи` | `card_lines` | 12 | fontlab_ui.py, proof.py |
| `полы` | `floors` | 12 | kerning.py |
| `причина` | `reason_key` | 12 | fontlab_ui.py |
| `прописная_р` | `cap_reference` | 12 | spacing.py |
| `раздвигать` | `should_push` | 12 | kerning.py |
| `сброс` | `reset_btn` | 12 | fontlab_ui.py |
| `ствол` | `stem_part` | 12 | spacing.py |
| `строка` | `row_offset` | 12 | kerning.py, proof.py |
| `тела` | `body_indices` | 12 | kerning.py |
| `чужих` | `foreign_count` | 12 | kerning.py |
| `языки` | `ui_languages` | 12 | fontlab_ui.py |
| `ПУСТО` | `EMPTY` | 11 | test_outcome.py |
| `без` | `without` | 11 | kerning.py, test_options.py |
| `мягко` | `soft_white` | 11 | test_options.py |
| `язык` | `langsys` | 11 | fontfile.py |
| `якорь` | `anchor` | 11 | fontfile.py |
| `L_п` | `L_right` | 10 | kerning.py |
| `R_л` | `R_left` | 10 | kerning.py |
| `вид_пары` | `pair_kind_val` | 10 | kerning.py |
| `вынос` | `overhang` | 10 | kerning.py, spacing.py |
| `высотаСправа` | `height_right` | 10 | spacing.py |
| `годны` | `valid_mask` | 10 | kerning.py |
| `делитель` | `splitter` | 10 | fontlab_ui.py |
| `длина` | `length` | 10 | kerning.py |
| `засечка` | `serif_val` | 10 | spacing.py |
| `зн` | `vals` | 10 | kerning.py |
| `измеренные` | `measured` | 10 | spacing.py |
| `карманы` | `pockets` | 10 | kerning.py |
| `компоненты` | `component_list` | 10 | fontlab_bridge.py |
| `лев` | `left_sb` | 10 | fontlab_ui.py |
| `нашёлся` | `found_index` | 10 | kerning.py |
| `нейтральный` | `neutral_value` | 10 | kerning.py |
| `низ_л` | `low_left` | 10 | kerning.py |
| `низ_п` | `low_right` | 10 | kerning.py |
| `обм` | `exchange` | 10 | zero.py |
| `обнимает` | `encloses` | 10 | kerning.py |
| `обнят` | `enclosed` | 10 | kerning.py |
| `откуда` | `source_type` | 10 | fontlab_ui.py |
| `отход` | `deviation` | 10 | kerning.py |
| `первый` | `first_glyph` | 10 | fontfile.py, fontlab_ui.py, gpos_kerning.py |
| `плотно` | `tight` | 10 | test_options.py |
| `покрытие` | `coverage_set` | 10 | fontfile.py, gpos_kerning.py |
| `полигон` | `poly` | 10 | geometry.py, proof.py |
| `полка` | `plateau_val` | 10 | spacing.py |
| `помечены` | `marked_set` | 10 | outcome.py |
| `прав` | `right_sb` | 10 | fontlab_ui.py |
| `прежние` | `previous_pairs` | 10 | kerning.py |
| `прежняя` | `previous_point` | 10 | zero.py |
| `приставка` | `prefix_str` | 10 | kerning.py |
| `причины` | `reasons` | 10 | fontlab_ui.py |
| `прокрутка` | `scroll_area` | 10 | fontlab_ui.py |
| `ровно` | `flat_val` | 10 | spacing.py, test_options.py |
| `рост_к_капители` | `x_to_cap_ratio` | 10 | zero.py |
| `сверка` | `verification` | 10 | fontlab_ui.py |
| `свой_код` | `own_code` | 10 | spacing.py |
| `слова` | `words` | 10 | compare_reference.py, fontlab_ui.py |
| `снаружи` | `outside` | 10 | zero.py |
| `собрать` | `collect` | 10 | kerning.py, test_fontfile.py |
| `стенка_л` | `wall_left` | 10 | spacing.py |
| `стенка_п` | `wall_right` | 10 | spacing.py |
| `столбцы` | `columns` | 10 | kerning.py |
| `строчная` | `lowercase_ref` | 10 | spacing.py |
| `члены` | `members` | 10 | kerning.py |
| `ш1` | `w1` | 10 | auto.py |
| `карта` | `reverse_map` | 9 | fontfile.py |
| `подпись` | `caption` | 9 | fontlab_ui.py, proof.py |
| `просветы` | `counters` | 9 | test_outcome.py, zero.py |
| `тип` | `lookup_type` | 9 | fontfile.py |
| `широкая_u` | `wide_u` | 9 | synthetic.py, test_synthetic.py |
| `_НА_РОСТЕ` | `_AT_X_HEIGHT` | 8 | kerning.py, spacing.py |
| `белое` | `white_space` | 8 | spacing.py, test_options.py |
| `важность` | `importance` | 8 | kerning.py |
| `верхП` | `high_right` | 8 | kerning.py |
| `виджет` | `widget_item` | 8 | fontlab_ui.py |
| `внутри` | `inside` | 8 | zero.py |
| `высотаЗоны` | `zone_max_height` | 8 | spacing.py |
| `глиф` | `stem_glyph` | 8 | spacing.py |
| `глифы` | `glyph_indices` | 8 | kerning.py |
| `действие` | `action` | 8 | fontlab_ui.py |
| `дописать` | `write_missing` | 8 | test_outcome.py |
| `единицы` | `units` | 8 | kerning.py |
| `законы_основ` | `base_laws` | 8 | kerning.py |
| `записать` | `write_file` | 8 | export.py |
| `защищены` | `protected_dict` | 8 | fontlab_ui.py |
| `источники` | `zero_sources` | 8 | fontlab_ui.py |
| `исходник` | `source_master` | 8 | verify_export.py |
| `к_код` | `neighbor_code` | 8 | kerning.py |
| `кернятся` | `kerned_glyphs` | 8 | report.py |
| `код_базы` | `base_glyph_code` | 8 | spacing.py |
| `колонки` | `column_rects` | 8 | fontlab_ui.py |
| `корни` | `roots` | 8 | geometry.py |
| `край_л` | `left_edge` | 8 | spacing.py |
| `круг` | `circle` | 8 | synthetic.py, test_fontfile.py |
| `кэш` | `shape_cache` | 8 | kerning.py |
| `л0` | `left_median` | 8 | zero.py |
| `лучше` | `best_score` | 8 | kerning.py |
| `малые` | `small_cap_items` | 8 | spacing.py |
| `метки` | `marks` | 8 | fontfile.py, kerning.py |
| `на_ряд` | `per_row` | 8 | spacing.py |
| `на_ряд_ровно` | `per_row_flat` | 8 | spacing.py |
| `обход` | `traversal` | 8 | spacing.py |
| `обычные` | `regular_path` | 8 | fontlab_ui.py |
| `окна` | `windows` | 8 | fontlab_ui.py |
| `отрезков` | `segment_count` | 8 | zero.py |
| `п0` | `right_median` | 8 | zero.py |
| `п1` | `preset1` | 8 | auto.py |
| `п2` | `preset2` | 8 | auto.py |
| `первая` | `first_row` | 8 | kerning.py |
| `пересеч` | `intersections` | 8 | zero.py |
| `по_просвету` | `by_counter` | 8 | zero.py |
| `поле_подписи` | `caption_margin` | 8 | fontlab_ui.py |
| `поле_сейчас` | `current_sidebearing` | 8 | spacing.py |
| `полоса` | `band` | 8 | spacing.py |
| `правится` | `needs_edit` | 8 | spacing.py |
| `предел_прописных` | `uppercase_limit` | 8 | spacing.py |
| `прописной` | `is_cap_case` | 8 | spacing.py |
| `простые` | `plain_pairs` | 8 | fontlab_bridge.py |
| `разбор` | `decomposed` | 8 | unicode_props.py |
| `размер` | `size_text` | 8 | fontlab_ui.py |
| `разницы` | `differences` | 8 | spacing.py |
| `расхождений` | `discrepancy_count` | 8 | compare_reference.py |
| `с_места` | `in_place` | 8 | fontlab_ui.py |
| `свежий` | `is_fresh` | 8 | fontlab_ui.py |
| `сверху` | `from_top` | 8 | spacing.py |
| `сжата` | `compressed` | 8 | kerning.py |
| `символ` | `symbol_fn` | 8 | fontlab_ui.py |
| `сказать` | `report_diff` | 8 | compare_reference.py |
| `скодом` | `with_code` | 8 | kerning.py, web.py |
| `средние` | `middle_values` | 8 | spacing.py |
| `стороны` | `hand_sides` | 8 | spacing.py |
| `строчная_р` | `lowercase_ref_sb` | 8 | spacing.py |
| `строчные` | `lowercase_flags` | 8 | kerning.py |
| `ступени` | `precision_levels` | 8 | kerning.py |
| `сумма` | `total_weight` | 8 | spacing.py |
| `сырые` | `raw_gaps` | 8 | kerning.py |
| `тело_л` | `body_left` | 8 | kerning.py |
| `тело_п` | `body_right` | 8 | kerning.py |
| `фигуры` | `layer_shapes` | 8 | fontlab_bridge.py |
| `ход` | `step_fn` | 8 | auto.py, kerning.py |
| `худшее` | `worst_depths` | 8 | auto.py |
| `целиком` | `whole_result` | 8 | test_options.py, test_outcome.py |
| `цельЛ` | `target_left` | 8 | spacing.py |
| `цельП` | `target_right` | 8 | spacing.py |
| `ш2` | `stem2` | 8 | auto.py |
| `ядро` | `core` | 8 | spacing.py |
| `ярус` | `tier` | 8 | kerning.py |
| `крупные` | `largest` | 7 | test_outcome.py, test_report.py |
| `лукапы` | `lookup_list` | 7 | fontfile.py |
| `программа` | `charstring_program` | 7 | fontfile.py |
| `с_полями` | `with_sidebearings` | 7 | test_options.py |
| `сдвинуть` | `shift_anchor` | 7 | fontfile.py |
| `узел` | `ast_node` | 7 | build_web.py, test_build.py |
| `безКода` | `no_code` | 6 | spacing.py |
| `белые` | `white_values` | 6 | spacing.py |
| `буква` | `letter_char` | 6 | proof.py, spacing.py |
| `вариант` | `candidate_plan` | 6 | kerning.py |
| `вход` | `entry_depths` | 6 | spacing.py |
| `выбился` | `exceeded` | 6 | spacing.py |
| `выровненный` | `aligned_master` | 6 | auto.py |
| `доступно` | `available_width` | 6 | fontlab_ui.py |
| `ждём` | `expected_pairs` | 6 | fontlab_ui.py |
| `жёстко` | `hard_white` | 6 | test_options.py |
| `заголовки` | `headers` | 6 | fontlab_ui.py |
| `замер` | `measure_group` | 6 | spacing.py |
| `засечка_вес` | `serif_weighted` | 6 | spacing.py |
| `значок` | `icon` | 6 | fontlab_ui.py |
| `имена_мастеров` | `master_name_list` | 6 | fontlab_bridge.py |
| `имя_глифа` | `glyph_name_of` | 6 | spacing.py |
| `индекс` | `name_index` | 6 | kerning.py |
| `индексы` | `lookup_indices` | 6 | fontfile.py, gpos_kerning.py |
| `исключений` | `exception_count` | 6 | kerning.py |
| `как` | `source_description` | 6 | fontlab_ui.py |
| `капитель_тела` | `body_cap_height` | 6 | kerning.py |
| `ключи` | `pair_keys_iter` | 6 | outcome.py |
| `код_основы` | `base_glyph_code_val` | 6 | spacing.py |
| `кубик` | `cubic_segment` | 6 | geometry.py |
| `левая` | `left_widget` | 6 | fontlab_ui.py |
| `локаль` | `locale` | 6 | fontlab_ui.py |
| `ломаная` | `polyline` | 6 | test_options.py |
| `лучших` | `best_count` | 6 | zero.py |
| `макс_R` | `max_right` | 6 | kerning.py |
| `мк` | `our_kern` | 6 | compare_reference.py |
| `можно_стоп` | `can_stop_progress` | 6 | fontlab_ui.py |
| `мёртвая` | `dead_zone_val` | 6 | kerning.py |
| `назвать` | `name_group` | 6 | kerning.py |
| `неприкосновенных` | `protected_count` | 6 | kerning.py |
| `нехватка` | `shortage` | 6 | kerning.py |
| `новое` | `new_value` | 6 | kerning.py |
| `номер_мастера` | `master_number` | 6 | fontlab_bridge.py |
| `особое` | `special_text` | 6 | fontlab_ui.py |
| `по_H` | `by_h_letter` | 6 | zero.py |
| `по_доле` | `by_fraction` | 6 | zero.py |
| `по_имени` | `by_name_dict` | 6 | spacing.py |
| `по_штамбу` | `by_stem` | 6 | auto.py |
| `подтянуть` | `pull_in` | 6 | kerning.py |
| `половина` | `half_count` | 6 | fontlab_ui.py |
| `полпросвета` | `half_counter` | 6 | spacing.py |
| `последняя` | `last_index` | 6 | kerning.py |
| `правЛ` | `correction_left` | 6 | spacing.py |
| `правП` | `correction_right` | 6 | spacing.py |
| `правая` | `right_widget` | 6 | fontlab_ui.py |
| `правлено` | `edited_count` | 6 | fontlab_bridge.py |
| `правленые` | `edited_glyphs` | 6 | fontlab_ui.py |
| `правятся` | `edited_names` | 6 | auto.py |
| `предел_строчных` | `lowercase_limit` | 6 | spacing.py |
| `прежнее` | `previous_window` | 6 | fontlab_ui.py |
| `прописные` | `uppercase_set` | 6 | zero.py |
| `просвет_р` | `counter_ref` | 6 | spacing.py |
| `род` | `kind_matrix` | 6 | kerning.py |
| `рост_букв` | `letter_x_height` | 6 | kerning.py |
| `ростКапители` | `smallcap_height` | 6 | spacing.py |
| `ручные` | `hand_spaced_dict` | 6 | spacing.py |
| `ряд_значений` | `value_row` | 6 | kerning.py |
| `рёбра` | `edges_list` | 6 | geometry.py |
| `с_кернингом` | `with_kerning` | 6 | fontlab_ui.py |
| `с_чернилами` | `with_ink` | 6 | zero.py |
| `свойства` | `context` | 6 | kerning.py |
| `символы` | `chars` | 6 | fontlab_ui.py |
| `сосед` | `neighbor` | 6 | kerning.py |
| `составЛ` | `left_composition` | 6 | kerning.py |
| `составП` | `right_composition` | 6 | kerning.py |
| `станет` | `after_values` | 6 | report.py |
| `ступень` | `precision_step` | 6 | kerning.py |
| `тела_строки` | `row_bodies` | 6 | kerning.py |
| `тело_hi_л` | `body_hi_left` | 6 | kerning.py |
| `у` | `guess_val` | 6 | spacing.py |
| `укрытое` | `shelter_weighted` | 6 | spacing.py |
| `фичи` | `ot_layout` | 6 | fontlab_bridge.py |
| `форма_глифа` | `glyph_shape_fn_local` | 6 | kerning.py |
| `фп` | `shape_right` | 6 | kerning.py |
| `шир` | `width_val` | 6 | fontlab_ui.py |
| `ширина_базы` | `base_width` | 6 | spacing.py |
| `широкие` | `proportional` | 6 | test_options.py |
| `штамбы` | `stem_values` | 6 | spacing.py |
| `эк` | `ref_kern` | 6 | compare_reference.py |
| `экран` | `screen_rect_available` | 6 | fontlab_ui.py |
| `я` | `anc` | 6 | fontfile.py |
| `ячейка` | `cell_val` | 6 | kerning.py |
| `МОДУЛИ` | `MODULES_LIST` | 5 | build_fontlab_script.py, test_build.py |
| `дерево` | `ast_tree` | 5 | build_web.py, test_build.py |
| `засечка_внизу` | `serif_below` | 5 | test_options.py |
| `к1` | `class1_dict` | 5 | fontfile.py |
| `к2` | `class2_dict` | 5 | fontfile.py |
| `кресты` | `intersections_x` | 5 | test_geometry.py |
| `локальные` | `local_subrs` | 5 | fontfile.py |
| `мастер_с_f` | `master_with_f` | 5 | test_options.py |
| `мягкое` | `soft_space` | 5 | test_options.py |
| `номера` | `lookup_indices_list` | 5 | fontfile.py |
| `полигоны` | `polygons_list` | 5 | test_geometry.py |
| `разные` | `differing` | 5 | compare_reference.py |
| `расширение` | `extension` | 5 | test_reference.py, web.py |
| `с_цифрами` | `with_figures` | 5 | test_options.py |
| `срезы` | `slices_dir` | 5 | compare_reference.py, test_reference.py |
| `тег` | `tag_name` | 5 | fontfile.py |
| `SL_п` | `right_SL` | 4 | kerning.py |
| `SR_л` | `left_SR` | 4 | kerning.py |
| `_НА_КАПИТЕЛИ` | `_ON_SMALLCAPS` | 4 | spacing.py |
| `_ШТАМБОВЫЕ` | `_STEM_LETTERS` | 4 | spacing.py |
| `_буквы` | `_letters` | 4 | fontlab_ui.py |
| `_имя` | `_glyph_name` | 4 | fontlab_ui.py |
| `_поле` | `_sidebearing` | 4 | fontlab_ui.py |
| `_р` | `_rgt` | 4 | zero.py |
| `hi_п` | `hi_r` | 4 | kerning.py |
| `lo_п` | `lo_r` | 4 | kerning.py |
| `ПАКЕТ` | `PACKAGE` | 4 | build_fontlab_script.py, test_build.py |
| `адрес` | `url` | 4 | fontlab_ui.py |
| `апроши` | `spacing_enabled` | 4 | fontlab_ui.py |
| `верх_тела` | `body_top` | 4 | kerning.py |
| `взять` | `take_columns` | 4 | kerning.py |
| `вид_л` | `left_kind` | 4 | kerning.py |
| `вид_п` | `right_kind` | 4 | kerning.py |
| `во_всю` | `full_width` | 4 | fontlab_ui.py |
| `вставка` | `article_html` | 4 | build_web.py |
| `вся` | `total_serif` | 4 | spacing.py |
| `выгрузка` | `exported_master` | 4 | verify_export.py |
| `габарит_л` | `left_extent` | 4 | kerning.py |
| `главная` | `is_primary` | 4 | fontlab_ui.py |
| `готовые` | `ready_subtables` | 4 | fontfile.py |
| `границы` | `bounds_pen` | 4 | fontfile.py |
| `грубо` | `rough_estimate` | 4 | kerning.py |
| `да` | `yes_button` | 4 | fontlab_ui.py |
| `далеко` | `far_threshold` | 4 | kerning.py |
| `дальше` | `next_point` | 4 | fontlab_ui.py |
| `длины` | `lengths` | 4 | kerning.py |
| `до_нормы` | `before_preset` | 4 | test_options.py |
| `добавка` | `added_glyphs` | 4 | test_outcome.py |
| `долиЛ` | `fraction_l` | 4 | spacing.py |
| `долиП` | `fraction_r` | 4 | spacing.py |
| `есть_классы` | `existing_classes` | 4 | fontlab_ui.py |
| `есть_пары` | `existing_pairs` | 4 | fontlab_ui.py |
| `задеты` | `touched_glyphs` | 4 | fontfile.py |
| `законы` | `law_parts` | 4 | kerning.py |
| `заменить` | `replace_writes` | 4 | test_outcome.py |
| `засечка_до` | `serif_limit` | 4 | spacing.py |
| `знаков` | `glyph_count` | 4 | fontlab_ui.py |
| `каретки` | `caret_list` | 4 | fontfile.py |
| `классы1` | `class1_defs` | 4 | gpos_kerning.py |
| `классы2` | `class2_defs` | 4 | gpos_kerning.py |
| `классы_ряда` | `row_classes` | 4 | kerning.py |
| `кодовые` | `encoded_glyphs` | 4 | fontlab_ui.py |
| `крайний` | `extreme_selector` | 4 | spacing.py |
| `левое_базы` | `base_left` | 4 | spacing.py |
| `левый_край` | `left_edge_coords` | 4 | kerning.py |
| `левый_п` | `right_left_edges` | 4 | kerning.py |
| `лиг` | `lig_attach` | 4 | fontfile.py |
| `макс_обнимает` | `max_enclosures` | 4 | kerning.py |
| `мин_L` | `min_left` | 4 | kerning.py |
| `мин_обнят` | `min_enclosed` | 4 | kerning.py |
| `на_сетке` | `on_grid` | 4 | zero.py |
| `ненули` | `nonzero_counts` | 4 | kerning.py |
| `нет` | `no_button` | 4 | fontlab_ui.py |
| `новый` | `new_font_bytes` | 4 | web.py |
| `номерО` | `part_index_o` | 4 | kerning.py |
| `номерЧ` | `part_index_ch` | 4 | kerning.py |
| `обнимает_л` | `enclosures_l` | 4 | kerning.py |
| `обнят_п` | `enclosed_r` | 4 | kerning.py |
| `опорные_замеры` | `reference_measurements` | 4 | spacing.py |
| `остаток` | `remainder` | 4 | kerning.py |
| `отмечать` | `highlight` | 4 | fontlab_ui.py |
| `отпечаток` | `fingerprint_value` | 4 | fontlab_ui.py |
| `пары_знаков` | `glyph_pair_dict` | 4 | fontfile.py |
| `периметр` | `perimeter` | 4 | zero.py |
| `по_коду` | `by_code` | 4 | outcome.py |
| `по_левым` | `by_left` | 4 | kerning.py |
| `по_правым` | `by_right` | 4 | kerning.py |
| `по_сторонам` | `per_side_result` | 4 | test_options.py |
| `по_телу` | `guard_by_body` | 4 | kerning.py |
| `поле_H` | `sidebearing_h` | 4 | spacing.py |
| `полно` | `full_budget` | 4 | kerning.py |
| `полузазоров` | `half_clearances` | 4 | kerning.py |
| `правое_базы` | `base_right` | 4 | spacing.py |
| `правый_край` | `right_edge_coords` | 4 | kerning.py |
| `предел_л` | `limit_l` | 4 | spacing.py |
| `предел_п` | `limit_r` | 4 | spacing.py |
| `представитель` | `representative` | 4 | kerning.py |
| `равные` | `equal_count` | 4 | zero.py |
| `разброс` | `spread` | 4 | zero.py |
| `разброс_доли` | `fraction_spread` | 4 | zero.py |
| `растянуть` | `stretch_cols` | 4 | fontlab_ui.py |
| `рисунки` | `drawings` | 4 | test_fontfile.py |
| `род_л` | `left_genus` | 4 | kerning.py |
| `рост_тела` | `body_height` | 4 | kerning.py |
| `ряды_классов` | `class_rows` | 4 | kerning.py |
| `с_разрядкой` | `with_looseness` | 4 | spacing.py |
| `своё_правило` | `explicit_rule` | 4 | spacing.py |
| `скрипт` | `script_code` | 4 | build_web.py |
| `снизу` | `cut_below` | 4 | kerning.py |
| `снятые` | `rejected_rows` | 4 | fontlab_ui.py |
| `срезать` | `trim_lowercase` | 4 | kerning.py |
| `стойка_сдвинута` | `stem_shifted` | 4 | fontfile.py |
| `столкновения` | `collisions_list` | 4 | kerning.py |
| `страница` | `page_tab` | 4 | fontlab_ui.py |
| `суффикс` | `suffix_text` | 4 | fontlab_ui.py |
| `тело_lo_л` | `left_body_lo` | 4 | kerning.py |
| `токен` | `token_item` | 4 | fontfile.py |
| `тысячные` | `thousandths` | 4 | kerning.py |
| `уже` | `already_added` | 4 | spacing.py |
| `фаза` | `phase` | 4 | kerning.py |
| `формат` | `window_mode` | 4 | fontlab_ui.py |
| `цифра` | `is_figure` | 4 | kerning.py |
| `цифра_л` | `left_is_figure` | 4 | kerning.py |
| `цифры_вместе` | `figures_together` | 4 | kerning.py |
| `частьО` | `part_O` | 4 | kerning.py |
| `шапка` | `header_label` | 4 | fontlab_ui.py |
| `Прежний` | `PreviousStub` | 3 | test_report.py |
| `без_пары` | `unmatched_glyphs` | 3 | verify_export.py |
| `видел` | `seen_anchors` | 3 | fontfile.py |
| `владелец` | `owner_glyph` | 3 | fontfile.py |
| `выделенные` | `selected_kern` | 3 | test_outcome.py |
| `выкл` | `figures_off` | 3 | test_outcome.py |
| `высота_строки` | `line_height` | 3 | proof.py |
| `выход` | `output_path` | 3 | proof.py |
| `готовый` | `exported_font` | 3 | test_fontfile.py |
| `записи` | `kern_records` | 3 | fontfile.py |
| `знак_со_входом` | `glyph_with_entry` | 3 | test_options.py |
| `исходники` | `source_files` | 3 | build_web.py |
| `куда` | `new_indices` | 3 | fontfile.py |
| `лишнее` | `excess_args` | 3 | fontfile.py |
| `м2` | `master2` | 3 | test_options.py |
| `маска` | `mask_image` | 3 | proof.py |
| `мастера_с_цифрами` | `masters_with_figures` | 3 | test_outcome.py |
| `набрать` | `typeset` | 3 | proof.py |
| `найдено` | `found_fonts` | 3 | test_reference.py |
| `нужно` | `required_count` | 3 | fontfile.py |
| `перенос` | `index_mapping` | 3 | fontfile.py |
| `перо_сдвинуто` | `pen_shifted` | 3 | fontfile.py |
| `письма` | `script_tags` | 3 | fontfile.py |
| `план2` | `plan2` | 3 | test_options.py |
| `раскладки` | `layouts` | 3 | proof.py |
| `рисунок` | `drawing` | 3 | proof.py |
| `с_символами` | `with_symbols` | 3 | test_options.py |
| `случайный_контур` | `random_contour` | 3 | test_geometry.py |
| `со` | `with_serif` | 3 | test_options.py |
| `срез` | `handle_fraction` | 3 | synthetic.py |
| `старые` | `old_records` | 3 | fontfile.py |
| `старый` | `legacy_lookup_obj` | 3 | fontfile.py |
| `файл` | `ttf_file` | 3 | verify_export.py |
| `ширина_снята` | `width_cleared` | 3 | fontfile.py |
| `_откуда` | `_from_source` | 2 | fontlab_ui.py |
| `СТРОКИ` | `PROOF_LINES` | 2 | proof.py |
| `ХВОСТ` | `FOOTER` | 2 | build_fontlab_script.py |
| `ШАПКА` | `HEADER` | 2 | build_fontlab_script.py |
| `вид_` | `check_kind` | 2 | web.py |
| `вместе` | `combined_width` | 2 | test_outcome.py |
| `все` | `all_fonts` | 2 | test_reference.py |
| `дефис` | `hyphen_glyph` | 2 | test_options.py |
| `диагональ` | `diagonal_contours` | 2 | test_options.py |
| `дуга` | `arc_glyph` | 2 | test_options.py |
| `ж` | `wgt` | 2 | test_options.py |
| `засечки` | `serifs_glyph` | 2 | test_options.py |
| `изменены` | `changed_chars` | 2 | web.py |
| `исходное` | `original_spacing` | 2 | test_options.py |
| `массив` | `mark_array` | 2 | fontfile.py |
| `мастера_с_кавычкой` | `masters_with_quote` | 2 | test_outcome.py |
| `модули` | `loaded_modules` | 2 | test_build.py |
| `найти` | `find_references` | 2 | test_reference.py |
| `ненулевых` | `nonzero_count` | 2 | test_options.py |
| `отказ` | `unsupported_error` | 2 | web.py |
| `поправка` | `correction_scale` | 2 | test_options.py |
| `поток` | `worker_stream` | 2 | build_web.py |
| `профиль_по_строкам` | `profile_by_rows` | 2 | test_geometry.py |
| `прошло` | `elapsed_time` | 2 | compare_reference.py |
| `рост_` | `x_height_val` | 2 | test_options.py |
| `с_t` | `with_t` | 2 | test_outcome.py |
| `свободнее` | `looser_spacing` | 2 | test_options.py |
| `свободно` | `loose_result` | 2 | test_options.py |
| `сильно` | `strong_strength` | 2 | test_options.py |
| `скобка` | `bracket_contours` | 2 | test_options.py |
| `слабо` | `weak_strength` | 2 | test_options.py |
| `снята` | `removed_kern` | 2 | test_outcome.py |
| `стили` | `styles_css` | 2 | build_web.py |
| `теги` | `feature_tags` | 2 | fontfile.py |
| `только` | `only_period` | 2 | test_options.py |
| `умолчания` | `default_values` | 2 | build_web.py |
| `что` | `check_what` | 2 | web.py |
| `мастер_` | `master_idx` | 1 | test_report.py |
