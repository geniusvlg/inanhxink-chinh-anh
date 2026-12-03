from PIL import Image, ImageOps
import os
from pathlib import Path
import numpy as np

# A4 portrait at 300 DPI. Each photo is exactly 6 cm x 9 cm.
# 3 columns x 3 rows = 9 photos per sheet. Further photos go on the next page.
# Leftover space is split across the outer margins and the gaps between photos.
# Each photo sits inside its slot with white padding, then a light gray cut line.
DPI = 300
A4_WIDTH_CM = 21.0
A4_HEIGHT_CM = 29.7
PHOTO_WIDTH_CM = 6.0
PHOTO_HEIGHT_CM = 9.0
COLS = 3
ROWS = 3
IMAGES_PER_PAGE = COLS * ROWS
CUT_PADDING_CM = 0.25
CUT_BORDER_CM = 0.035
CUT_BORDER_COLOR = (176, 176, 176)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp"}


def cm_to_px(cm):
    return int(round(cm / 2.54 * DPI))


def centered_gaps(extra_px, gap_count):
    """Split leftover pixels across outer margins and the gaps between photos."""
    if extra_px < 0:
        raise ValueError(f"Photos do not fit on the page ({-extra_px} px over)")
    base, remainder = divmod(extra_px, gap_count)
    gaps = [base] * gap_count
    for i in range(remainder):
        if i % 2 == 0:
            gaps[i // 2] += 1
        else:
            gaps[-(i // 2) - 1] += 1
    return gaps


def slot_origins(gaps, cell_px):
    origins = []
    cursor = gaps[0]
    for gap in gaps[1:]:
        origins.append(cursor)
        cursor += cell_px + gap
    return origins


def page_layout():
    page_w = cm_to_px(A4_WIDTH_CM)
    page_h = cm_to_px(A4_HEIGHT_CM)
    cell_w = cm_to_px(PHOTO_WIDTH_CM)
    cell_h = cm_to_px(PHOTO_HEIGHT_CM)
    gaps_x = centered_gaps(page_w - COLS * cell_w, COLS + 1)
    gaps_y = centered_gaps(page_h - ROWS * cell_h, ROWS + 1)
    xs = slot_origins(gaps_x, cell_w)
    ys = slot_origins(gaps_y, cell_h)
    return page_w, page_h, cell_w, cell_h, xs, ys


def remove_black_bars(img, threshold=30):
    img_array = np.array(img)

    if len(img_array.shape) == 3:
        row_brightness = np.mean(img_array, axis=(1, 2))
    else:
        row_brightness = np.mean(img_array, axis=1)

    top = 0
    for i, brightness in enumerate(row_brightness):
        if brightness > threshold:
            top = i
            break

    bottom = len(row_brightness) - 1
    for i in range(len(row_brightness) - 1, -1, -1):
        if row_brightness[i] > threshold:
            bottom = i
            break

    if bottom > top:
        return img.crop((0, top, img.width, bottom + 1)), (top, bottom)

    return img, (0, img.height - 1)


def open_for_print(img_path):
    img = Image.open(img_path)
    img = ImageOps.exif_transpose(img) or img
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[-1])
        return background
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def fit_on_cell(img, cell_w, cell_h):
    original_height = img.height
    img, (top_crop, bottom_crop) = remove_black_bars(img)
    removed = 0
    if top_crop > 0 or bottom_crop < original_height - 1:
        removed = top_crop + (original_height - bottom_crop - 1)

    rotated = img.width > img.height
    if rotated:
        img = img.rotate(-90, expand=True)

    pad = cm_to_px(CUT_PADDING_CM)
    img.thumbnail((cell_w - 2 * pad, cell_h - 2 * pad), Image.LANCZOS)
    cell = Image.new("RGB", (cell_w, cell_h), (255, 255, 255))
    paste_x = (cell_w - img.width) // 2
    paste_y = (cell_h - img.height) // 2
    cell.paste(img, (paste_x, paste_y))
    return cell, removed, rotated


def list_images(folder):
    files = []
    for name in os.listdir(folder):
        if Path(name).suffix.lower() in IMAGE_EXTENSIONS:
            files.append(os.path.join(folder, name))
    files.sort()
    return files


def draw_cut_border(canvas, x, y, cell_w, cell_h):
    """Light cut line just outside the slot. White padding stays inside the slot."""
    width = cm_to_px(CUT_BORDER_CM)
    if width < 1:
        return
    color = CUT_BORDER_COLOR
    canvas.paste(Image.new("RGB", (cell_w + 2 * width, width), color), (x - width, y - width))
    canvas.paste(Image.new("RGB", (cell_w + 2 * width, width), color), (x - width, y + cell_h))
    canvas.paste(Image.new("RGB", (width, cell_h), color), (x - width, y))
    canvas.paste(Image.new("RGB", (width, cell_h), color), (x + cell_w, y))


def save_page(canvas, output_file):
    canvas.save(
        output_file,
        quality=95,
        format="JPEG",
        subsampling=0,
        optimize=True,
    )


def create_a4_pages(input_folder, output_paths):
    image_files = list_images(input_folder)
    if not image_files:
        print(f"No images found in '{input_folder}'!")
        return 0

    page_w, page_h, cell_w, cell_h, xs, ys = page_layout()
    pages = [
        image_files[i:i + IMAGES_PER_PAGE]
        for i in range(0, len(image_files), IMAGES_PER_PAGE)
    ]
    if len(pages) != len(output_paths):
        raise RuntimeError("Page count does not match output paths")

    print(f"Found {len(image_files)} images")
    print(f"A4 pages: {len(pages)} ({COLS}x{ROWS}, {IMAGES_PER_PAGE} photos per page)")
    print(f"Page size: {page_w}x{page_h} px ({A4_WIDTH_CM} x {A4_HEIGHT_CM} cm at {DPI} DPI)")
    print(f"Photo size: {cell_w}x{cell_h} px ({PHOTO_WIDTH_CM} x {PHOTO_HEIGHT_CM} cm)")

    saved = 0
    for page_index, page_files in enumerate(pages):
        canvas = Image.new("RGB", (page_w, page_h), (255, 255, 255))
        for slot, img_path in enumerate(page_files):
            row = slot // COLS
            col = slot % COLS
            try:
                img = open_for_print(img_path)
                cell, removed, rotated = fit_on_cell(img, cell_w, cell_h)
                if removed:
                    print(f"  → Removed {removed}px of black bars from {os.path.basename(img_path)}")
                if rotated:
                    print(f"  → Rotating landscape image 90° clockwise: {os.path.basename(img_path)}")
                canvas.paste(cell, (xs[col], ys[row]))
                draw_cut_border(canvas, xs[col], ys[row], cell_w, cell_h)
                print(
                    f"Placed image {slot + 1}/{len(page_files)} on page {page_index + 1}: "
                    f"{os.path.basename(img_path)}"
                )
            except Exception as e:
                print(f"Error processing {img_path}: {e}")

        output_file = output_paths[page_index]
        save_page(canvas, output_file)
        print(f"\nCollage saved to: {output_file}")
        saved += 1

    return saved


def main():
    print("=" * 60)
    print("inanhxink_6x9")
    print("=" * 60)

    images_folder = "your_images"
    output_folder = "output_images_6x9"

    if not os.path.exists(images_folder):
        os.makedirs(images_folder)
        print(f"\n✓ Created '{images_folder}' folder!")
        print("\nFIRST TIME SETUP:")
        print(f"1. Create subfolders inside the '{images_folder}' folder")
        print("2. Place your images in each subfolder")
        print("3. Run this program again to create A4 sheets")
        print("\nSupported formats: JPG, JPEG, PNG, BMP, GIF, WEBP")
        print("Each photo is printed at 6 cm x 9 cm, 9 photos per A4 page.")
        print("=" * 60)
        return

    if not os.path.exists(output_folder):
        os.makedirs(output_folder)
        print(f"✓ Created '{output_folder}' folder for output files\n")

    subfolders = []
    for item in os.listdir(images_folder):
        item_path = os.path.join(images_folder, item)
        if os.path.isdir(item_path):
            subfolders.append(item)

    if not subfolders:
        print(f"No subfolders found in '{images_folder}'!")
        print("Please create subfolders and add images to them.")
        return

    print(f"Found {len(subfolders)} subfolder(s) to process:\n")

    for idx, subfolder_name in enumerate(sorted(subfolders), 1):
        print(f"\n{'=' * 60}")
        print(f"Processing folder {idx}/{len(subfolders)}: {subfolder_name}")
        print(f"{'=' * 60}")

        subfolder_path = os.path.join(images_folder, subfolder_name)
        image_files = list_images(subfolder_path)
        if not image_files:
            print(f"⚠ No images found in '{subfolder_name}' - skipping")
            continue

        page_count = (len(image_files) + IMAGES_PER_PAGE - 1) // IMAGES_PER_PAGE
        output_paths = []
        for page in range(1, page_count + 1):
            if page_count == 1:
                filename = f"{subfolder_name}.jpg"
            else:
                filename = f"{subfolder_name}_{page}.jpg"
            output_paths.append(os.path.join(output_folder, filename))

        create_a4_pages(subfolder_path, output_paths)
        for output_file in output_paths:
            print(f"✓ Saved: {output_file}")

    print("\n" + "=" * 60)
    print(f"✓ All done! A4 sheets are in '{output_folder}/'")
    print("=" * 60)


if __name__ == "__main__":
    main()
