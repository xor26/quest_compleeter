#!/usr/bin/env python3
"""Script to organize frames and clean up old directories."""

import os
import shutil
from pathlib import Path

def main():
    # Create frames directory if it doesn't exist
    frames_dir = Path("frames")
    frames_dir.mkdir(exist_ok=True)
    
    # Check if data directory exists and remove it
    data_dir = Path("data")
    if data_dir.exists() and data_dir.is_dir():
        print("Removing old data directory...")
        shutil.rmtree(data_dir)
        print("Removed data directory")
    
    # Check if visualizations directory exists and remove it
    viz_dir = Path("visualizations")
    if viz_dir.exists() and viz_dir.is_dir():
        print("Removing old visualizations directory...")
        shutil.rmtree(viz_dir)
        print("Removed visualizations directory")
    
    print("Frame organization complete!")

if __name__ == "__main__":
    main()