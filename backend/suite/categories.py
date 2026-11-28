"""12 ana menü kategorisi ve sol menü girdileri (katalog §17). Menü girdisi = (etiket, modül id, araç grubu)."""

CATEGORIES = [
    ("overview", "01", "Overview", "Genel bakış", [
        ("System Dashboard", 1, None), ("Project Manager", 2, "project"), ("Experiment Manager", 2, "experiment")]),
    ("hardware", "02", "Hardware & Sensors", "Donanım ve sensörler", [
        ("Hardware Manager", 3, None), ("Driver Framework", 4, None), ("Sensor Library", 5, None),
        ("Channel Configuration", 6, None), ("Signal Conditioning", 7, None)]),
    ("daq", "03", "Data Acquisition", "Veri toplama", [
        ("Acquisition Engine", 8, None), ("Timebase & Synchronization", 9, None), ("Trigger & Event Engine", 10, None),
        ("DAQ Integrity Monitor", 11, None), ("Performance Profiler", 12, None)]),
    ("live", "04", "Live Instruments", "Canlı enstrümanlar", [
        ("Digital Oscilloscope", 13, None), ("Measurement Panel", 14, None), ("Signal Generator", 15, None),
        ("Serial Communication Monitor", 16, None), ("Protocol Analyzer", 17, None),
        ("Recording & Playback", 18, None), ("Virtual Hardware Lab", 19, None)]),
    ("signal", "05", "Signal Analysis", "Sinyal analizi", [
        ("Signal Processing Engine", 20, None), ("Digital Filter Studio", 21, None), ("FFT Analyzer", 22, None),
        ("Spectrogram & Wavelet", 23, None), ("Time Domain Analysis", 24, None), ("Statistical Analysis", 25, None),
        ("Transient Analyzer", 26, None), ("Cross-channel Analysis", 27, None), ("Mathematical Channels", 28, None),
        ("Sensor Fusion", 29, None), ("Reference Comparison", 30, None)]),
    ("engineering", "06", "Engineering Analysis", "Mühendislik analizi", [
        ("Vibration Analysis", 31, None), ("Rotating Machinery", 32, None), ("Bearing & Gearbox", 33, None),
        ("Impact & Shock", 34, None), ("Modal & Structural Dynamics", 35, None), ("Acoustic & NVH", 36, None),
        ("Strain, Stress & Force", 37, None), ("Fatigue & Durability", 38, None),
        ("Electrical & Power Quality", 39, None), ("Thermal Measurement", 40, None), ("Pressure & Flow", 41, None),
        ("Motion & Position", 42, None), ("Environmental Monitoring", 43, None), ("Battery Analysis", 44, None),
        ("Structural Health Monitoring", 45, None)]),
    ("metrology", "07", "Metrology & Quality", "Metroloji ve kalite", [
        ("Calibration Studio", 46, None), ("Measurement Uncertainty", 47, None),
        ("Metrological Traceability", 48, None), ("Statistical Process Control", 49, None),
        ("Measurement Audit & Validation", 50, None)]),
    ("automation", "08", "Test Automation", "Test otomasyonu", [
        ("Automated Test Sequencer", 51, None), ("Test Procedure Library", 52, None),
        ("Acceptance & Limit Testing", 53, None), ("Hardware Output & Control", 54, None)]),
    ("data", "09", "Data & Reporting", "Veri ve raporlama", [
        ("Session Manager", 55, None), ("Data Explorer", 56, None), ("Format Interoperability", 57, None),
        ("Experiment Notebook", 58, None), ("Experiment Comparison", 59, None), ("Dashboard Designer", 60, None),
        ("3D Visualization", 61, None), ("Camera & Video Studio", 62, None), ("Report Designer", 63, None)]),
    ("ai", "10", "AI & Intelligence", "Yapay zekâ", [
        ("AI Signal Intelligence", 64, None), ("Machine Learning Lab", 65, None), ("Predictive Maintenance", 66, None)]),
    ("integrations", "11", "Integrations", "Entegrasyonlar", [
        ("Python & Scripting", 67, None), ("Plugin Manager", 68, None),
        ("Industrial Communication Gateway", 69, None)]),
    ("labmgmt", "12", "Laboratory Management", "Laboratuvar yönetimi", [
        ("Remote Laboratory", 70, "remote"), ("User & Permission Management", 70, "users"),
        ("Equipment Management", 70, "equipment"), ("Security & Backup", 70, "security")]),
]

# modül id aralıkları -> kategori (katalog §A–I numaralandırması ile menü gruplamasının tutarlılığı)
EXPECTED_MODULES = 70
EXPECTED_CATEGORIES = 12
