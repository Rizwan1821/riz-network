import React, {useEffect, useState} from "react";
import {createRoot} from "react-dom/client";

function Status() {
  const [value, setValue] = useState("Waiting");
  useEffect(() => {
    fetch("/api/version", {method: "POST"}).then(response => {
      if (!response.ok) throw new Error();
      return response.json();
    }).then(result => setValue(result.version)).catch(() => setValue("Unavailable"));
  }, []);
  return <main><h1>Private application</h1><output>{value}</output></main>;
}
createRoot(document.getElementById("root")).render(<Status />);
