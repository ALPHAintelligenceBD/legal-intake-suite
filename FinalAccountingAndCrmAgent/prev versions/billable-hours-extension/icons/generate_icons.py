"""
Generate placeholder icons for the Billable Hours Tracker extension.
Run this script to create the required icon files.

Requirements: pip install Pillow
"""

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("Please install Pillow: pip install Pillow")
    exit(1)

import os

# Icon sizes required by Chrome extension
SIZES = [16, 32, 48, 128]

# Colors
BG_COLOR = (26, 26, 46)  # Dark blue #1a1a2e
ACCENT_COLOR = (74, 222, 128)  # Green #4ade80

def create_icon(size):
    """Create a clock-style icon at the specified size."""
    # Create image with RGBA for transparency
    img = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Calculate dimensions
    margin = size * 0.1
    center = size / 2
    radius = (size / 2) - margin

    # Draw filled circle background
    draw.ellipse(
        [margin, margin, size - margin, size - margin],
        fill=BG_COLOR,
        outline=ACCENT_COLOR,
        width=max(1, int(size * 0.08))
    )

    # Draw clock hands
    hand_width = max(1, int(size * 0.08))

    # Hour hand (pointing to 12)
    hour_length = radius * 0.5
    draw.line(
        [(center, center), (center, center - hour_length)],
        fill=ACCENT_COLOR,
        width=hand_width
    )

    # Minute hand (pointing to 3)
    minute_length = radius * 0.7
    draw.line(
        [(center, center), (center + minute_length * 0.7, center + minute_length * 0.3)],
        fill=ACCENT_COLOR,
        width=hand_width
    )

    # Center dot
    dot_radius = max(1, int(size * 0.06))
    draw.ellipse(
        [center - dot_radius, center - dot_radius,
         center + dot_radius, center + dot_radius],
        fill=ACCENT_COLOR
    )

    return img

def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))

    for size in SIZES:
        icon = create_icon(size)
        filename = f"icon{size}.png"
        filepath = os.path.join(script_dir, filename)
        icon.save(filepath, 'PNG')
        print(f"Created {filename}")

    print("\nAll icons generated successfully!")

if __name__ == "__main__":
    main()
