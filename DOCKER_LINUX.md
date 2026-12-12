# Linux - Matchering 2.0 Docker Image

### [NEW! Try Matchering 2.0 WITHOUT Installation!](https://www.youtube.com/watch?v=Aw0nH6QqAck)

Make sure that your machine has at least **4 GB of RAM**.

1. Install **Docker Engine - Community** for:
   - **[CentOS](https://docs.docker.com/install/linux/docker-ce/centos/)**
   - **[Debian](https://docs.docker.com/install/linux/docker-ce/debian/)**
   - **[Fedora](https://docs.docker.com/install/linux/docker-ce/fedora/)**
   - **[Ubuntu](https://docs.docker.com/install/linux/docker-ce/ubuntu/)**
   - **[Binaries](https://docs.docker.com/install/linux/docker-ce/binaries/)**
2. *(Optional) Follow **[Post-installation steps for Linux](https://docs.docker.com/install/linux/linux-postinstall/)***
3. Run this command in the terminal:
   ```
   sudo docker run -dp 127.0.0.1:8360:8360 -v mgw-data:/app/data --name mgw-app --restart always sergree/matchering-web
   ```
4. Enjoy your **Matchering 2.0** at 🎉 **http://127.0.0.1:8360** 🎉 It will also run automatically at startup

*Running **Matchering** on a separate machine in your local network (a **Matchering Box**)? Replace `127.0.0.1` with its LAN address, like `-dp 192.168.1.50:8360:8360`. Don't remove the address completely: the port will be open on all network interfaces. The app has no login, so trusted networks only. See [Keep the Privacy]*

### IMPORTANT: Read the [Keep the Privacy] page if you would like to host our web application publicly!

## 💓 WhatBPM

Looking for the perfect BPM or key for a new EDM track?

**[Check out WhatBPM!](https://sergree.github.io/whatbpm)**

A completely free open-source web service from the author of Matchering.

[Keep the Privacy]: https://github.com/sergree/matchering/wiki/Keep-the-Privacy
