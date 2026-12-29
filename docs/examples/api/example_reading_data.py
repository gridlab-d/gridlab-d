"""
Created on 03/24/2026

This example shows how to read data out of GridLAB-D™ while the simulation is
running and writing this to a Parquet or HDF5 file on disk. The data of interest
is the indoor air temperature for each house. Use --format hdf5 to select HDF5;
Parquet is the default and requires pyarrow. HDF5 requires h5py.

The Parquet file has one row per simulation step, with simulation_time,
hvac_units_on_count, is_big_step, and air_temperature/<house name> columns.

To demonstrate the ability to record data in a more nuanced way, the example 
starts out stepping through time with a 60 second step size, recording data 
at every time step. If the HVAC systems for all houses reach a point where 
they are off for more than 30 minutes, the step size changes to 300 seconds
(five minutes). If any of the HVAC systems turn back on, the step size changes
back to 60 seconds. To effectively demonstrate this variable step size, the 
analysis is run for two days.

@author: Trevor Hardy
trevor.hardy@pnnl.gov
"""


import argparse
import gridlabd
from pathlib import Path
import os
from datetime import datetime, timedelta, timezone
import re
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pprint

def get_simulation_times(hdf5_file):
    """Read and parse simulation timestamps from HDF5."""
    if "simulation_time" not in hdf5_file:
        return None

    raw_times = hdf5_file["simulation_time"][:]
    sim_times = []
    for t in raw_times:
        if isinstance(t, bytes):
            t = t.decode("utf-8")
        try:
            sim_times.append(datetime.fromisoformat(str(t)))
        except ValueError:
            sim_times.append(str(t))

    return sim_times

def read_plot_data(filename):
    """Read the recorded data in either supported format."""
    path = Path(filename)
    if path.suffix.lower() == ".parquet":
        import pyarrow.parquet as parquet

        data = parquet.read_table(path).to_pydict()
        times = data["simulation_time"]
        temperatures = {
            name.removeprefix("air_temperature/"): values
            for name, values in data.items() if name.startswith("air_temperature/")
        }
        counts = data.get("hvac_units_on_count")
        big_steps = data.get("is_big_step")
    elif path.suffix.lower() in (".h5", ".hdf5"):
        import h5py

        with h5py.File(path, "r") as hdf5_file:
            times = get_simulation_times(hdf5_file)
            temperatures = {
                name: values[:]
                for name, values in hdf5_file.get("air_temperature", {}).items()
            }
            counts = hdf5_file["hvac_units_on_count"][:] if "hvac_units_on_count" in hdf5_file else None
            big_steps = hdf5_file["is_big_step"][:] if "is_big_step" in hdf5_file else None
    else:
        raise ValueError(f"Unsupported data format: {path}")
    if times is None:
        raise ValueError(f"No simulation_time data found in {path}")
    times = [datetime.fromisoformat(t) if isinstance(t, str) else t for t in times]
    return times, temperatures, counts, big_steps


def plot_air_temperature(filename="example_reading_data_output.parquet"):
    """
    Read air temperature data from a Parquet or HDF5 file and plot it.
    
    Args:
        filename (str): Path to the file containing temperature data.
    """
    sim_times, temperatures, _, is_big_step = read_plot_data(filename)
    if not temperatures:
        raise ValueError(f"No air temperature data found in {filename}")

    fig, ax = plt.subplots(figsize=(12, 6))
    for house_name, temps in temperatures.items():
        min_len = min(len(sim_times), len(temps))
        ax.plot(sim_times[:min_len], temps[:min_len], label=house_name, alpha=0.7)

    if is_big_step is not None:
        min_len_steps = min(len(sim_times), len(is_big_step))
        in_span = False
        span_start = None
        legend_label = "Big time step (300s)"
        for i in range(min_len_steps):
            t_start = sim_times[i - 1] if i > 0 else sim_times[0]
            if is_big_step[i]:
                if not in_span:
                    span_start = t_start
                    in_span = True
            elif in_span:
                ax.axvspan(span_start, t_start, color="red", alpha=0.2, label=legend_label)
                legend_label = "_nolegend_"
                in_span = False
        if in_span:
            ax.axvspan(span_start, sim_times[min_len_steps - 1], color="red", alpha=0.2, label=legend_label)

    ax.set_xlabel("Simulation Time")
    ax.set_ylabel("Air Temperature (°F)")
    ax.set_title("House Air Temperature Over Time")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    fig.autofmt_xdate()
    ax.legend(loc="best")
    ax.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.show()


def plot_hvac_units_on(filename="example_reading_data_output.parquet"):
    """Read HVAC on-count data from a Parquet or HDF5 file and plot it."""
    sim_times, _, on_counts, _ = read_plot_data(filename)
    if on_counts is None:
        raise ValueError(f"No hvac_units_on_count data found in {filename}")
    min_len = min(len(sim_times), len(on_counts))

    plt.figure(figsize=(12, 4))
    plt.plot(sim_times[:min_len], on_counts[:min_len], color="tab:orange", linewidth=1.8)
    plt.xlabel("Simulation Time")
    plt.ylabel("HVAC Units ON")
    plt.title("Number of HVAC Units ON Over Time")
    plt.gca().xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    plt.gcf().autofmt_xdate()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.show()


class DataRecorder:
    """Write simulation samples incrementally in the selected format."""

    def __init__(self, filename, data_format, houses):
        self.data_format = data_format
        self.houses = tuple(houses)
        if data_format == "parquet":
            import pyarrow as pa
            import pyarrow.parquet as parquet

            self.arrow = pa
            self.schema = pa.schema([
                ("simulation_time", pa.string()),
                ("hvac_units_on_count", pa.int32()),
                ("is_big_step", pa.bool_()),
                *[(f"air_temperature/{house}", pa.float32()) for house in self.houses],
            ])
            self.writer = parquet.ParquetWriter(filename, self.schema)
            self.rows = []
        elif data_format == "hdf5":
            import h5py

            self.writer = h5py.File(filename, "w")
            group = self.writer.create_group("air_temperature")
            self.writer.create_dataset("simulation_time", shape=(0,), maxshape=(None,),
                                       dtype=h5py.string_dtype(encoding="utf-8"))
            self.writer.create_dataset("hvac_units_on_count", shape=(0,), maxshape=(None,), dtype="i4")
            self.writer.create_dataset("is_big_step", shape=(0,), maxshape=(None,), dtype="i1")
            for house in self.houses:
                group.create_dataset(house, shape=(0,), maxshape=(None,), dtype="f")
        else:
            raise ValueError(f"Unsupported data format: {data_format}")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            if self.data_format == "parquet":
                self.flush()
        finally:
            self.writer.close()

    def flush(self):
        if self.rows:
            self.writer.write_table(self.arrow.Table.from_pylist(self.rows, schema=self.schema))
            self.rows.clear()

    def write(self, sim_time, air_dict, hvac_units_on_count, was_big_step):
        if set(air_dict) != set(self.houses):
            raise ValueError("House names changed during data collection")
        if self.data_format == "parquet":
            row = {
                "simulation_time": sim_time,
                "hvac_units_on_count": hvac_units_on_count,
                "is_big_step": was_big_step,
            }
            row.update({f"air_temperature/{house}": float(air_dict[house]) for house in self.houses})
            self.rows.append(row)
            if len(self.rows) >= 256:
                self.flush()
        else:
            values = {
                "simulation_time": sim_time,
                "hvac_units_on_count": hvac_units_on_count,
                "is_big_step": was_big_step,
            }
            values.update({f"air_temperature/{house}": air_dict[house] for house in self.houses})
            for name, value in values.items():
                dataset = self.writer[name]
                dataset.resize(dataset.shape[0] + 1, axis=0)
                dataset[-1] = value


def parse_temperature_data(air_dict):
    """
    Convert temperature values from strings with units to floats.
    
    Args:
        air_dict (dict): Dictionary with house names as keys and temperature 
                        values as strings with units (e.g., "72.5 degF")
    
    Returns:
        dict: Dictionary with house names as keys and temperature values as floats
    """
    parsed_data = {}
    for house, temp_str in air_dict.items():
        # Extract the numeric part by splitting on whitespace and taking the first element
        numeric_str = str(temp_str).split()[0]
        try:
            parsed_data[house] = float(numeric_str)
        except ValueError:
            # If conversion fails, try using regex to extract all numeric characters
            numeric_match = re.search(r'-?\d+\.?\d*', str(temp_str))
            if numeric_match:
                parsed_data[house] = float(numeric_match.group())
            else:
                print(f"Warning: Could not parse temperature for {house}: {temp_str}")
                parsed_data[house] = None
    return parsed_data

def parse_hvac_off_data(hvac_off_dict, hvac_load_dict, starttime, sim_time_dt):
    """
    Convert HVAC off time strings to datetime objects.
    
    Args:
        hvac_off_dict (dict): Dictionary with house names as keys and timestamp
                 strings as values formatted as "2023-07-01 00:22:29 PDT"
                 or "INIT"
        hvac_load_dict (dict): Dictionary with house names as keys and HVAC
                 load values (float or parseable numeric strings)
        starttime (datetime): Simulation start time used when value is "INIT"
        sim_time_dt (datetime): Current simulation time used when HVAC load
                 is non-zero
    
    Returns:
        dict: Dictionary with house names as keys and datetime objects as values
    """
    # Mapping of timezone abbreviations to UTC offsets
    timezone_map = {
        'PST': timezone(timedelta(hours=-8)),
        'PDT': timezone(timedelta(hours=-7)),
        'MST': timezone(timedelta(hours=-7)),
        'MDT': timezone(timedelta(hours=-6)),
        'CST': timezone(timedelta(hours=-6)),
        'CDT': timezone(timedelta(hours=-5)),
        'EST': timezone(timedelta(hours=-5)),
        'EDT': timezone(timedelta(hours=-4)),
    }
    
    parsed_data = {}
    for house, timestamp_str in hvac_off_dict.items():
        try:
            load_value = hvac_load_dict.get(house)
            if load_value is not None and float(load_value) != 0.0:
                parsed_data[house] = sim_time_dt
                continue

            if str(timestamp_str).strip() == "INIT":
                parsed_data[house] = starttime
                continue

            # Split the timestamp string to extract the datetime and timezone parts
            parts = str(timestamp_str).split()
            if len(parts) >= 3:
                date_part = parts[0]  # e.g., "2023-07-01"
                time_part = parts[1]  # e.g., "00:22:29"
                tz_part = parts[2]    # e.g., "PDT"
                
                # Parse the datetime part
                dt = datetime.fromisoformat(f"{date_part}T{time_part}")
                
                # Apply timezone if found in mapping
                if tz_part in timezone_map:
                    dt = dt.replace(tzinfo=timezone_map[tz_part])
                
                # Store as datetime object
                parsed_data[house] = dt
            else:
                print(f"Warning: Could not parse HVAC off time for {house}: {timestamp_str}")
                parsed_data[house] = None
        except ValueError as e:
            print(f"Warning: Error parsing HVAC off time for {house}: {timestamp_str} - {e}")
            parsed_data[house] = None
    
    return parsed_data


def parse_hvac_load_data(hvac_load_dict):
    """
    Convert HVAC load values from strings with kW units to floats.

    Args:
        hvac_load_dict (dict): Dictionary with house names as keys and load
                              values as strings with units (e.g., "3.25 kW")

    Returns:
        dict: Dictionary with house names as keys and load values as floats
    """
    parsed_data = {}
    for house, load_str in hvac_load_dict.items():
        numeric_str = str(load_str).replace("kW", "").strip()
        try:
            parsed_data[house] = float(numeric_str)
        except ValueError:
            numeric_match = re.search(r'-?\d+\.?\d*', str(load_str))
            if numeric_match:
                parsed_data[house] = float(numeric_match.group())
            else:
                print(f"Warning: Could not parse HVAC load for {house}: {load_str}")
                parsed_data[house] = None
    return parsed_data


def get_hvac_load_state(hvac_load_dict, threshold):
    """
    Convert HVAC load values to boolean on/off states using a threshold.

    Args:
        hvac_load_dict (dict): Dictionary with house names as keys and HVAC
                              load values (numeric or parseable strings)
        threshold (float): Threshold above which state is True

    Returns:
        dict: Dictionary with same keys and boolean state values
    """
    hvac_load_state = {}
    for house, load_value in hvac_load_dict.items():
        try:
            parsed_value = float(str(load_value).replace("kW", "").strip())
        except ValueError:
            numeric_match = re.search(r'-?\d+\.?\d*', str(load_value))
            if numeric_match:
                parsed_value = float(numeric_match.group())
            else:
                parsed_value = float("-inf")

        hvac_load_state[house] = parsed_value > threshold

    return hvac_load_state


def check_hvac_off_elapsed(hvac_off_dict, sim_time_obj, threshold_seconds=300):
    """
    Build a boolean dictionary indicating whether each HVAC off timestamp
    is older than the threshold relative to current simulation time.

    Args:
        hvac_off_dict (dict): Dictionary with house names as keys and datetime
                              objects as values
        sim_time_obj (datetime): Current simulation time
        threshold_seconds (int): Threshold in seconds (default: 300)

    Returns:
        dict: Dictionary with same keys as hvac_off_dict and boolean flags
    """
    elapsed_flags = {}
    threshold = timedelta(seconds=threshold_seconds)

    for house, off_time in hvac_off_dict.items():
        if not isinstance(off_time, datetime):
            elapsed_flags[house] = False
            continue

        # Align tz-awareness before subtraction to avoid TypeError.
        current_time = sim_time_obj
        if off_time.tzinfo is not None and current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=off_time.tzinfo)
        elif off_time.tzinfo is None and current_time.tzinfo is not None:
            off_time = off_time.replace(tzinfo=current_time.tzinfo)

        elapsed_flags[house] = (current_time - off_time) > threshold

    return elapsed_flags


def main():
    parser = argparse.ArgumentParser(description="Collect GridLAB-D simulation data.")
    parser.add_argument("--format", choices=("parquet", "hdf5"), default="parquet",
                        help="output format (default: %(default)s)")
    args = parser.parse_args()
    filename = f"example_reading_data_output.{'parquet' if args.format == 'parquet' else 'h5'}"

    os.chdir(Path(__file__).resolve().parent)
    gld = gridlabd.GridLabD()
    model_path = Path("house_with_solar_read_data")
    gld.set_working_directory(str(model_path))
    load_code = gld.load("houses.glm")
    if load_code != 0:
        raise RuntimeError(f"Failed to load model with error code {load_code}.")

    starttime_dt = datetime.fromisoformat(gld.get_starttime())
    stoptime_dt = starttime_dt + timedelta(days=2)
    gld.set_stoptime(datetime.isoformat(stoptime_dt))
    stoptime_dt = datetime.fromisoformat(gld.get_stoptime())
    house_dict = gld.get_objects_by_class(class_name="house")
    step_size = 60
    big_step_count = 0
    small_step_count = 0

    try:
        with DataRecorder(filename, args.format, house_dict) as recorder:
            status, sim_time = gld.get_time()
            sim_time_dt = datetime.fromisoformat(sim_time)
            while sim_time_dt < stoptime_dt:
                was_big_step = (step_size == 300)
                gld.set_time_step(step_size)
                error_code, sim_time = gld.step()
                if error_code != 0:
                    raise RuntimeError(f"Simulation step failed at {sim_time} with error code {error_code}.")
                sim_time_dt = datetime.fromisoformat(sim_time)

                messages = gld.get_messages()
                filtered_messages = [message for message in messages if message.get("type") == "ERROR"]
                if filtered_messages:
                    pprint(filtered_messages)
                gld.clear_messages()

                air_dict = gld.get_properties_by_class("house", "air_temperature")
                hvac_load_dict = gld.get_properties_by_class("house", "hvac_load")
                hvac_off_dict = gld.get_properties_by_class("house", "hvac_last_off")
                hvac_load_state = get_hvac_load_state(hvac_load_dict, threshold=1)
                hvac_units_on_count = sum(hvac_load_state.values())
                hvac_off_dict_parsed = parse_hvac_off_data(hvac_off_dict, hvac_load_dict, starttime_dt, sim_time_dt)
                hvac_off_elapsed_dict = check_hvac_off_elapsed(hvac_off_dict_parsed, sim_time_dt, threshold_seconds=120)

                if all(hvac_off_elapsed_dict.values()):
                    step_size = 300
                    big_step_count += 1
                else:
                    step_size = 60
                    small_step_count += 1

                recorder.write(sim_time, air_dict, hvac_units_on_count, was_big_step)
    finally:
        gld.stop()
        gld.exit_gld()

    print(f"big_step_count: {big_step_count}")
    print(f"small_step_count: {small_step_count}")
    plot_air_temperature(filename)
    # plot_hvac_units_on(filename)


if __name__ == "__main__":
    main()