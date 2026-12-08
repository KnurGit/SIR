import json
T = {  # kanoniczna nazwa -> (kategoria, pole profilu lub None)
 "Python":("jezyk","python"),"C++":("jezyk","cpp"),"C":("jezyk",None),"MATLAB":("narzedzie",None),"Simulink":("narzedzie",None),
 "LabVIEW":("narzedzie",None),"Git":("narzedzie",None),"GitLab CI":("narzedzie",None),"Linux":("system",None),"Docker":("narzedzie",None),
 "SSH":("narzedzie",None),"Excel":("narzedzie",None),"Jira":("narzedzie",None),"Confluence":("narzedzie",None),"Polarion":("narzedzie",None),
 "DOORS":("narzedzie",None),"TIA Portal":("narzedzie",None),"PLC Siemens":("narzedzie",None),"CI":("pojecie",None),
 "ROS":("robotyka","ros2"),"ROS 2":("robotyka","ros2"),"Gazebo":("robotyka",None),"RViz":("robotyka",None),"rosbag":("robotyka",None),
 "MoveIt 2":("robotyka",None),"Nav2":("robotyka",None),"SLAM":("robotyka",None),"ORB-SLAM3":("robotyka",None),"PCL":("robotyka",None),
 "Open3D":("robotyka",None),"OpenCV":("ai",None),"PyTorch":("ai",None),"TensorFlow":("ai",None),"TensorRT":("ai",None),"YOLO":("ai",None),
 "Jetson":("ai",None),"SolidWorks":("cad","cad_3d"),"CATIA":("cad","cad_3d"),"AutoCAD":("cad","cad_3d"),"Inventor":("cad","cad_3d"),
 "CAD":("cad","cad_3d"),"Ansys":("mes","mes_wytrzymalosc"),"MES":("mes","mes_wytrzymalosc"),"GD&T":("pojecie",None),"BOM":("pojecie",None),
 "STM32":("embedded","systemy_wbudowane"),"ESP32":("embedded","systemy_wbudowane"),"FreeRTOS":("embedded","systemy_wbudowane"),
 "Zephyr":("embedded","systemy_wbudowane"),"Altium":("elektronika",None),"KiCad":("elektronika",None),"CAN":("magistrala",None),
 "SPI":("magistrala",None),"I2C":("magistrala",None),"UART":("magistrala",None),"BLDC":("pojecie",None),"PCB":("pojecie",None),
 "BMS":("pojecie",None),"EMC":("pojecie",None),"HIL":("pojecie",None),"ISO 26262":("norma","fmea_hara_iso26262"),"IEC 61508":("norma",None),
 "ISO 13849":("norma",None),"ISO 12100":("norma",None),"FMEA":("safety","fmea_hara_iso26262"),"FTA":("safety","fmea_hara_iso26262"),
 "HARA":("safety","fmea_hara_iso26262"),"ASIL":("safety",None),"lidar":("sensor",None),"IMU":("sensor",None),"GPS RTK":("sensor",None),
 "mikrokontroler":("embedded","systemy_wbudowane"),
}
SYN = {  # ręcznie zdefiniowane synonimy / formy alternatywne -> forma kanoniczna
 "CPP":"C++","C plus plus":"C++","Robot Operating System":"ROS 2","ROS2":"ROS 2","FEM":"MES","metoda elementów skończonych":"MES",
 "skaner laserowy":"lidar","LiDAR":"lidar","mikrokontrolery ST":"STM32","Zephyr RTOS":"Zephyr","język C":"C","norma ISO26262":"ISO 26262",
 "ISO26262":"ISO 26262","Failure Mode and Effects Analysis":"FMEA","Controller Area Network":"CAN","Catia V5":"CATIA","Py":"Python",
 "magistrala CAN":"CAN","mikrokontrolery":"mikrokontroler","mikrokontrolerów":"mikrokontroler",
}
MAN = {"Pytom":"Python","RROS2":"ROS 2","Linuxx":"Linux","Solidwroks":"SolidWorks"}  # prosty słownik literówek (ocena 3.0)
DZIEDZINOWE = {  # pojęcia dziedzinowe używane w regułach niespójności: temat -> wzorce (regex, bez polskich znaków)
 "testy terenowe": ["poligon","wyjazd","w terenie","testach terenowych"],
 "dokumentacja": ["dokumentacj","interfejs"],
 "integracja sprzętu i oprogramowania": ["integracj","uruchomi"],
}
LEVELS = {"ekspercki":5,"bardzo dobry":4,"zaawansowany":4,"dobry":3,"średniozaawansowany":3,"średnio-zaawansowany":3,"podstawowy":2}
ROLE = {"Inżynier ROS":"inzynier_ros","Konstruktor Mechanik":"konstruktor_mechanik","Inżynier Safety / ISO 26262":"inzynier_safety_iso26262",
 "Inżynier Integracji i Testów Poligonowych":"inzynier_integracji_i_testow_poligonowych","Inżynier Percepcji / AI":"inzynier_percepcji_ai",
 "Inżynier Elektronik / Embedded":"inzynier_elektronik_embedded"}
KIERUNEK = {"automatyka i robotyka":"automatyka_i_robotyka","mechatronika":"mechatronika","informatyka":"informatyka",
 "mechanika i budowa maszyn":"mechanika_i_budowa_maszyn","elektronika":"elektronika"}
json.dump({"opis":"Słownik wzorcowy technologii, narzędzi, norm i pojęć dziedzinowych (nie zawiera listy literówek – te są wykrywane miarami odległości).",
 "terminy":{k:{"kategoria":v[0],"pole_profilu":v[1]} for k,v in T.items()},"synonimy":SYN,"literowki_reczne":MAN,
 "pojecia_dziedzinowe":DZIEDZINOWE,"poziomy":LEVELS,"role":ROLE,"kierunki":KIERUNEK},
 open("slownik_wzorcowy.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
print(len(T),"terminow")
